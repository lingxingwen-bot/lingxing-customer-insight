# -*- coding: utf-8 -*-
"""客户验收报告生成（基于 Word 模板，纯标准库）。

只填写客户 ID、客户名称、服务群名称和甲方名称；其余验收结果、日期、评价、
签字等字段保持模板原样留空，方便实施同事打印/发送给客户验收盖章。
"""
import io
import os
import re
import zipfile

TEMPLATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "acceptance_report.docx")

_P_RE = re.compile(r"<w:p(?:\s[^>]*)?/>|<w:p(?:\s[^>]*)?>.*?</w:p>", re.S)
_WT_RE = re.compile(r"(<w:t(?:\s[^>]*)?>)(.*?)(</w:t>)", re.S)
_ILLEGAL_FILENAME_RE = re.compile(r'[\\/:*?"<>|\r\n\t]+')


class TemplateError(RuntimeError):
    pass


def _xml_escape(text):
    return (str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _paragraph_text(block):
    return "".join(m.group(2) for m in _WT_RE.finditer(block))


def _with_space_preserve(open_tag, text):
    if text and (text[0].isspace() or text[-1].isspace()) and "xml:space" not in open_tag:
        return open_tag[:-1] + ' xml:space="preserve">'
    return open_tag


def _set_wt_texts(block, texts):
    """按顺序改写段落内各 <w:t> 的文本（不改变段落和文字样式）。"""
    matches = list(_WT_RE.finditer(block))
    if len(matches) != len(texts):
        raise TemplateError("模板段落结构不符合预期：w:t 数量不匹配")
    for m, text in reversed(list(zip(matches, texts))):
        open_tag = _with_space_preserve(m.group(1), text)
        repl = open_tag + _xml_escape(text) + m.group(3)
        block = block[:m.start()] + repl + block[m.end():]
    return block


def _replace_first_text_paragraph(xml, needle, new_text):
    for m in _P_RE.finditer(xml):
        block = m.group(0)
        if not block.endswith("</w:p>"):
            continue
        if _paragraph_text(block) != needle:
            continue
        wts = list(_WT_RE.finditer(block))
        if not wts:
            raise TemplateError("模板段落中没有可填写文本：%s" % needle)
        texts = [new_text] + [""] * (len(wts) - 1)
        return xml[:m.start()] + _set_wt_texts(block, texts) + xml[m.end():]
    raise TemplateError("模板中未找到标题段落：%s" % needle)


def _fill_group_paragraph(xml, group_text):
    for m in _P_RE.finditer(xml):
        block = m.group(0)
        if not block.endswith("</w:p>"):
            continue
        if not _paragraph_text(block).startswith("专属售后微信群："):
            continue
        wts = list(_WT_RE.finditer(block))
        if not wts:
            continue
        texts = [group_text] + [""] * (len(wts) - 1)
        return xml[:m.start()] + _set_wt_texts(block, texts) + xml[m.end():]
    raise TemplateError("模板中未找到「专属售后微信群」段落")


def _display_units(text):
    return sum(2 if ord(ch) > 127 else 1 for ch in str(text or ""))


def _fill_party_a_paragraph(xml, customer_name):
    for m in _P_RE.finditer(xml):
        block = m.group(0)
        if not block.endswith("</w:p>"):
            continue
        text = _paragraph_text(block)
        if "甲方：" not in text or "乙方：" not in text:
            continue
        wts = list(_WT_RE.finditer(block))
        raw_texts = [wt.group(2) for wt in wts]
        b_idx = next((i for i, t in enumerate(raw_texts) if "乙方：" in t), None)
        if b_idx is None or b_idx < 2:
            raise TemplateError("模板甲方段落结构不符合预期")
        prefix = "甲方：" + str(customer_name or "")
        # 保持「乙方」起始位置大致对齐（原模板中「甲方：」+ 32+1+6+1 个空格后接乙方）
        spaces = max(4, 46 - _display_units(prefix))
        texts = [""] * len(raw_texts)
        texts[0] = prefix
        texts[1] = " " * spaces
        for i in range(2, b_idx):
            texts[i] = ""
        for i in range(b_idx, len(raw_texts)):
            texts[i] = raw_texts[i]
        return xml[:m.start()] + _set_wt_texts(block, texts) + xml[m.end():]
    raise TemplateError("模板中未找到甲方 / 乙方签字段落")


def build_report(customer_id, customer_name, group_names):
    """返回按模板填好客户信息的 .docx 二进制内容。"""
    cid = str(customer_id or "").strip()
    name = str(customer_name or "").strip()
    groups = []
    for g in (group_names or []):
        g = str(g or "").strip()
        if g and g not in groups:
            groups.append(g)

    title = "领星ERP项目验收报告"
    if cid or name:
        title += "-" + cid + ((" " + name) if name else "")
    if groups:
        group_text = "专属售后微信群：" + "".join("【%s】" % g for g in groups)
    else:
        # 没有同步到群信息时保留模板原有占位提示
        group_text = "专属售后微信群：【         领星ERP售后服务群】"
    party_a = name or ""

    if not os.path.isfile(TEMPLATE_PATH):
        raise TemplateError("验收单模板缺失：%s" % TEMPLATE_PATH)
    try:
        with zipfile.ZipFile(TEMPLATE_PATH, "r") as zin:
            infos = zin.infolist()
            blobs = {i.filename: zin.read(i.filename) for i in infos}
            doc_xml = blobs["word/document.xml"].decode("utf-8")
            doc_xml = _replace_first_text_paragraph(doc_xml, "领星ERP项目验收报告", title)
            doc_xml = _fill_group_paragraph(doc_xml, group_text)
            doc_xml = _fill_party_a_paragraph(doc_xml, party_a)
            blobs["word/document.xml"] = doc_xml.encode("utf-8")
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
                for info in infos:
                    zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    zi.compress_type = info.compress_type
                    zi.external_attr = info.external_attr
                    zout.writestr(zi, blobs[info.filename])
            return out.getvalue()
    except zipfile.BadZipFile as e:
        raise TemplateError("验收单模板损坏：%s" % e)


def filename(customer_id, customer_name):
    cid = _ILLEGAL_FILENAME_RE.sub("", str(customer_id or "").strip())
    name = _ILLEGAL_FILENAME_RE.sub("", str(customer_name or "").strip())
    base = "领星ERP项目验收报告-" + cid + name
    base = base.strip("-")[:80] or "领星ERP项目验收报告"
    return base + ".docx"
