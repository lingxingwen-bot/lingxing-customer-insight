#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给内置的 wecom-agent 应用 Windows 管理员兼容补丁（构建 zip 时调用）。

背景：上游 wecom-agent 的 decrypt/windows/scope.py 与 scope.ps1 默认拒绝
提权（管理员）会话，并且只接受文件属主 SID 与当前用户 SID 完全相同；
在 Windows 的 Administrator 账户 / 管理员身份启动场景下会导致
"Elevated and service sessions are not permitted." 或
"Data owner does not match current Windows user."，无法读取本机企微数据。

本补丁保留原有安全边界（必须同一 Windows 用户 SID、同一交互式会话、
本地固定/可移动磁盘、拒绝重解析点、拒绝服务会话 Session 0、拒绝其他用户
profile），只做三点兼容：
1. 允许管理员交互式会话（Session > 0）运行，不再因为 IsInRole(Administrator) 拒绝；
2. 数据目录 / 文件属主为 BUILTIN\\Administrators（S-1-5-32-544）且当前用户
   属于本机管理员组时视为合法（管理员创建的目录属主通常是 Administrators）；
3. 兼容 PowerShell 管道传递 32 位密钥时的 UTF-8 BOM（否则 fromhex 报 position 0）。

上游仓库：https://github.com/freanocank/wecom-agent
用法：python patch_wecom_agent.py <vendor/wecom-agent 目录>
"""
import os
import sys

MARKER = "CI-ADMIN-PATCH"


class PatchError(RuntimeError):
    pass


def _read(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        text = f.read()
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _write(path, text):
    if MARKER not in text:
        text = text.rstrip("\n") + "\n# " + MARKER + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise PatchError("补丁匹配失败（%s）：期望 1 处，实际 %d 处；上游 wecom-agent 代码可能已变化" % (label, count))
    return text.replace(old, new, 1)


def patch_scope_ps1(text):
    if MARKER in text:
        return text
    anchor = "$caller = $identity.User\n"
    if text.count(anchor) != 1:
        raise PatchError("补丁匹配失败（scope.ps1 caller）：期望 1 处，实际 %d 处" % text.count(anchor))
    text = text.replace(
        anchor,
        anchor + "$isAdminMember = (@($identity.Groups | Where-Object { $_.Value -eq 'S-1-5-32-544' }).Count -gt 0)\n",
        1,
    )
    text = _replace_once(
        text,
        "    if ($session -le 0 -or $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {\n"
        "        throw 'Elevated and service sessions are not permitted.'\n"
        "    }\n",
        "    if ($session -le 0) {\n"
        "        throw 'Service sessions are not permitted.'\n"
        "    }\n",
        "scope.ps1 live check",
    )
    text = _replace_once(
        text,
        "if (-not $caller.Equals($owner)) { throw 'Data owner does not match current Windows user.' }",
        "if (-not $caller.Equals($owner) -and -not ($isAdminMember -and $owner.Value -eq 'S-1-5-32-544')) "
        "{ throw 'Data owner does not match current Windows user.' }",
        "scope.ps1 owner check",
    )
    return text


def patch_scope_py(text):
    if MARKER in text:
        return text
    text = _replace_once(
        text,
        '        if win32ts.ProcessIdToSessionId(os.getpid()) <= 0 or shell.IsUserAnAdmin():\n'
        '            raise PermissionError("An unelevated desktop session is required")\n',
        '        if win32ts.ProcessIdToSessionId(os.getpid()) <= 0:\n'
        '            raise PermissionError("A desktop session is required")\n',
        "scope.py session check",
    )
    old_owner = (
        '        descriptor = security.GetFileSecurity(str(path), security.OWNER_SECURITY_INFORMATION)\n'
        '        if descriptor.GetSecurityDescriptorOwner() != caller:\n'
        '            raise PermissionError("File owner does not match current Windows user")\n'
    )
    new_owner = (
        '        descriptor = security.GetFileSecurity(str(path), security.OWNER_SECURITY_INFORMATION)\n'
        '        _owner = descriptor.GetSecurityDescriptorOwner()\n'
        '        if _owner != caller:\n'
        '            _admin_member = False\n'
        '            try:\n'
        '                _tok = security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)\n'
        '                try:\n'
        '                    _groups = security.GetTokenInformation(_tok, security.TokenGroups)\n'
        '                finally:\n'
        '                    _tok.Close()\n'
        '                _admin_member = any(\n'
        '                    security.ConvertSidToStringSid(_g[0]) == "S-1-5-32-544" for _g in _groups\n'
        '                )\n'
        '            except Exception:\n'
        '                _admin_member = False\n'
        '            if not (_admin_member and security.ConvertSidToStringSid(_owner) == "S-1-5-32-544"):\n'
        '                raise PermissionError("File owner does not match current Windows user")\n'
    )
    text = _replace_once(text, old_owner, new_owner, "scope.py owner check")
    return text


def patch_run_ps1(text):
    # 兼容旧版已打过管理员补丁（只有 OutputEncoding + 标记）的 vendor：补上 sync-batch 分发。
    if "sync-batch" in text:
        return text
    if MARKER not in text:
        old = "$ErrorActionPreference = 'Stop'\n"
        new = (
            "$ErrorActionPreference = 'Stop'\n"
            "$OutputEncoding = [System.Text.UTF8Encoding]::new($false)\n"
        )
        text = _replace_once(text, old, new, "run.ps1 output encoding")
    # Windows 批量同步：把 `sync-batch` 分发到同目录的 wecom_batch.py，避免每个群都重新
    # 取密钥 + 解密整库（单次固定 ~30s，逐群调用会让几十个群耗时几十分钟）。
    old_call = (
        "    $m.Groups[1].Value | python -X utf8 \"$here\\wecom_win.py\" @Rest\n"
        "    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
    )
    new_call = (
        "    if (@($Rest).Count -gt 0 -and $Rest[0] -eq 'sync-batch') {\n"
        "        $batchArgs = @($Rest | Select-Object -Skip 1)\n"
        "        $m.Groups[1].Value | python -X utf8 \"$here\\wecom_batch.py\" @batchArgs\n"
        "        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
        "    } else {\n"
        "        $m.Groups[1].Value | python -X utf8 \"$here\\wecom_win.py\" @Rest\n"
        "        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
        "    }\n"
    )
    text = _replace_once(text, old_call, new_call, "run.ps1 sync-batch dispatch")
    return text


def patch_wecom_win_py(text):
    if MARKER in text:
        return text
    old = "key = bytes.fromhex(sys.stdin.readline(128).strip())"
    new = 'key = bytes.fromhex(sys.stdin.readline(128).strip().lstrip("\\ufeff"))'
    text = _replace_once(text, old, new, "wecom_win.py key BOM")
    return text


PATCHES = (
    ("scope.ps1", patch_scope_ps1),
    ("scope.py", patch_scope_py),
    ("run.ps1", patch_run_ps1),
    ("wecom_win.py", patch_wecom_win_py),
)


def patch_vendor(vendor_dir):
    win_dir = os.path.join(vendor_dir, "decrypt", "windows")
    if not os.path.isdir(win_dir):
        raise PatchError("wecom-agent 目录不完整：找不到 decrypt\\windows：%s" % vendor_dir)
    if not os.path.isfile(os.path.join(win_dir, "wecom_batch.py")):
        raise PatchError("wecom-agent 缺少批量同步辅助文件：%s" % os.path.join(win_dir, "wecom_batch.py"))
    for name, fn in PATCHES:
        path = os.path.join(win_dir, name)
        if not os.path.isfile(path):
            raise PatchError("wecom-agent 缺少文件：%s" % path)
        original = _read(path)
        patched = fn(original)
        if patched != original:
            _write(path, patched)
    return win_dir


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        sys.stderr.write("usage: python patch_wecom_agent.py <vendor/wecom-agent>\n")
        return 2
    try:
        patch_vendor(argv[0])
    except PatchError as e:
        sys.stderr.write("[wecom-agent patch] FAILED: %s\n" % e)
        return 1
    print("[wecom-agent patch] admin compatibility + batch sync patch ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
