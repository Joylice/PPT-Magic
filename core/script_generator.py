"""
Script Generator - Use LLM to generate narration scripts for each slide.
Supports OpenAI-compatible APIs.

Security: Input size limit, error sanitization, base_url HTTPS enforcement.
"""
import json
import os
import sys

# Add parent dir to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import load_config, MAX_LLM_INPUT_CHARS, ALLOWED_URL_SCHEMES
from core.utils import _sanitize_error


SYSTEM_PROMPT = """你是一位专业的数字人汇报员，正在面向听众进行 PPT 语音讲解。请根据提供的 PPT 幻灯片内容，用自然流畅的口语化语言生成讲解稿。

## 规则
1. 不要逐字念 PPT 文字，而是理解后用自己的话讲出来
2. 语速适中，每页讲解词控制在 200-400 字
3. 对数据：先说结论，再说关键数字（如"百分之二十三"而非"23%"）
4. 用"首先...其次...最后..."等逻辑连接词
5. 每页结尾用一句话总结，并自然过渡到下一页
6. 纯口语化，不含任何标注、编号或格式标记
7. 不出现"标题""这一页写着"等暴露媒介的话
8. 关键数据前可加"值得强调的是""需要特别注意的是"
"""


USER_TEMPLATE = """请为以下 PPT 第 {slide_num} 页（共 {total} 页）生成语音讲解稿。

页面内容：
{slide_content}

请直接输出口语化讲解词，不要包含任何标注或格式。"""


def generate_script(slide_content, slide_num, total_slides):
    """
    Generate a narration script for a single slide.

    Args:
        slide_content: Raw text content of the slide
        slide_num: Current slide number (1-based)
        total_slides: Total number of slides

    Returns:
        str: Generated narration script
    """
    # Input size limit (DoS protection)
    if slide_content and len(slide_content) > MAX_LLM_INPUT_CHARS:
        slide_content = slide_content[:MAX_LLM_INPUT_CHARS] + "\n[内容已截断]"

    config = load_config()

    api_key = config.get("openai_api_key", "")
    if not api_key:
        return _fallback_script(slide_content, slide_num, total_slides)

    # Validate base_url scheme (defense in depth)
    base_url = config.get("openai_base_url", "https://api.openai.com/v1")
    if not base_url.startswith(ALLOWED_URL_SCHEMES):
        return _fallback_script(slide_content, slide_num, total_slides)

    try:
        from openai import OpenAI

        client = OpenAI(
            api_key=api_key,
            base_url=base_url,
        )

        user_msg = USER_TEMPLATE.format(
            slide_num=slide_num,
            total=total_slides,
            slide_content=slide_content,
        )

        response = client.chat.completions.create(
            model=config.get("openai_model", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.7,
            max_tokens=800,
            timeout=30,  # Request timeout (seconds)
        )

        return response.choices[0].message.content.strip()

    except Exception as e:
        # Log sanitized error, fall back to template
        print(f"[LLM Error] {_sanitize_error(e)}")
        return _fallback_script(slide_content, slide_num, total_slides)


def generate_all_scripts(slides, progress_callback=None):
    """
    Generate narration scripts for all slides.

    Args:
        slides: List of slide dicts from ppt_parser
        progress_callback: Function(current, total) for progress updates

    Returns:
        list: List of {"index": int, "script": str} dicts
    """
    total = len(slides)
    results = []

    for i, slide in enumerate(slides):
        if progress_callback:
            progress_callback(i + 1, total)

        script = generate_script(
            slide.get("raw_text", ""),
            slide["index"],
            total,
        )
        results.append({"index": slide["index"], "script": script})

    return results


def _fallback_script(slide_content, slide_num, total_slides):
    """Generate a simple fallback script when no API key is configured."""
    lines = slide_content.split("\n")
    content_lines = [
        line for line in lines
        if line.strip() and not line.startswith("[")
    ]

    parts = []
    if slide_num == 1:
        parts.append("各位好，今天我为大家进行汇报。")

    if content_lines:
        parts.append(f"我们来看第{slide_num}页的内容。")
        for line in content_lines[:3]:
            text = line.replace("- ", "").strip()
            if text:
                parts.append(text)

    if slide_num < total_slides:
        parts.append("接下来我们看下一页。")
    else:
        parts.append("以上就是今天汇报的全部内容，感谢大家的聆听。")

    return "。".join(parts) + "。"
