"""Script generation and processing functions."""

import json

from src.api.schemas import (
    CLAUDE_MODEL,
    DeepDiveRequest,
    LengthMode,
    ScriptSegment,
    ScriptSegmentItem,
    SegmentType,
)
from src.briefing.content import FormattedContentForScript
from src.briefing.generation_errors import catch_async_generation_errors
from src.briefing.length_rules import LENGTH_RULES
from src.config import get_settings
from src.prompts import (
    PromptRenderer,
    get_segment_display_names,
    get_writing_style,
    render_prompt,
)
from src.tools.deep_dive_agent import research_deep_dive
from src.utils.claude import FALLBACK_BETA, FALLBACKS, Effort, get_claude_client, reply_text
from src.utils.timezone import get_user_now


def _collect_script_text(segments: list[ScriptSegment], up_to_segment_idx: int, up_to_item_idx: int) -> str:
    """Collect all script text up to a specific point."""
    texts = []
    for seg_idx, segment in enumerate(segments):
        for item_idx, item in enumerate(segment.items):
            if seg_idx < up_to_segment_idx:
                texts.append(item.text)
            elif seg_idx == up_to_segment_idx and item_idx < up_to_item_idx:
                texts.append(item.text)
    return "\n\n".join(texts)


def _collect_script_text_after(segments: list[ScriptSegment], from_segment_idx: int, from_item_idx: int) -> str:
    """Collect all script text after a specific point."""
    texts = []
    for seg_idx, segment in enumerate(segments):
        for item_idx, item in enumerate(segment.items):
            if seg_idx > from_segment_idx:
                texts.append(item.text)
            elif seg_idx == from_segment_idx and item_idx > from_item_idx:
                texts.append(item.text)
    return "\n\n".join(texts)


@catch_async_generation_errors(
    fallback_fn=None  # Not recoverable
)
async def process_deep_dives(
    _briefing_id: int,
    segments: list[ScriptSegment],
    writing_style: str,
    prompt_renderer: PromptRenderer = None,
) -> list[ScriptSegment]:
    """Process script items marked for deep dive research.

    Args:
        segments: The script segments with potential deep_dive items
        writing_style: Writing style to pass to deep dive agent
        prompt_renderer: Optional renderer to track prompts for storage

    Returns:
        Updated segments with deep dive items expanded with researched content
    """
    deep_dive_index = 0

    for seg_idx, segment in enumerate(segments):
        for item_idx, item in enumerate(segment.items):
            if not item.deep_dive:
                continue

            deep_dive_index += 1
            topic = item.deep_dive.topic
            context = item.deep_dive.context
            url = item.deep_dive.url

            print(f"[Deep Dive {deep_dive_index}] Researching: {topic}")

            script_before = _collect_script_text(segments, seg_idx, item_idx)
            if item.text.strip():
                script_before = f"{script_before}\n\n{item.text}" if script_before else item.text

            script_after = _collect_script_text_after(segments, seg_idx, item_idx)

            result = await research_deep_dive(
                topic=topic,
                context=context,
                url=url,
                writing_style=writing_style,
                script_before=script_before,
                script_after=script_after,
            )

            if prompt_renderer:
                prompt_renderer.add_prompt(f"deep_dive_{deep_dive_index}_prompt", result.user_prompt)
                prompt_renderer.add_prompt(f"deep_dive_{deep_dive_index}_response", result.full_response)

            # Append the researched content to the intro text
            item.text = f"{item.text}\n\n{result.script_text}" if item.text.strip() else result.script_text
            item.deep_dive = None  # Clear the deep_dive field after processing
            print(f"[Deep Dive {deep_dive_index}] Generated {len(result.script_text)} chars")

    return segments


@catch_async_generation_errors(
    fallback_fn=lambda segments,
    user_timezone=None,
    prompt_renderer=None: "Today's Briefing"  # It's OK if this step fails, return this title
)
async def generate_briefing_title(
    _briefing_id: int,
    segments: list[ScriptSegment],
    user_timezone: str = None,
    prompt_renderer: PromptRenderer = None,
) -> str:
    """Generate a brief, descriptive title for the briefing based on its content."""
    today = get_user_now(user_timezone)
    date_str = today.strftime("%-m/%-d/%y")

    all_text = []
    for segment in segments:
        for item in segment.items:
            all_text.append(item.text[:200])

    content_summary = " ".join(all_text)[:1500]

    user_prompt = render_prompt(
        "briefing_title.jinja2",
        content_summary=content_summary,
    )

    if prompt_renderer:
        prompt_renderer.add_prompt("title_prompt", user_prompt)

    # max_tokens covers Claude's thinking as well as the few words of the title.
    response = await get_claude_client().beta.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=2000,
        output_config={"effort": Effort.LOW.value},
        betas=[FALLBACK_BETA],
        fallbacks=FALLBACKS,
        messages=[{"role": "user", "content": user_prompt}],
    )
    topic_words = reply_text(response).strip()
    topic_words = topic_words.strip('"\'.,')
    return f"{date_str} - {topic_words}"

@catch_async_generation_errors(
    fallback_fn=None  # Not recoverable
)
async def generate_script_with_claude(
    _briefing_id: int,
    content: FormattedContentForScript,
    length_mode: LengthMode,
    segment_order: list[str],
    include_music: bool,
    writing_style: str,
    user_timezone: str,
    prompt_renderer: PromptRenderer,
    news_exclusions: list[str],
    deep_dive_count: int,
) -> list[ScriptSegment]:
    """Use Claude to generate the radio script.

    Args:
        content: FormattedContentForScript from gather_all_content
        length_mode: LengthMode.SHORT or LengthMode.LONG - determines target duration and word count
        segment_order: Order of segments
        include_music: Whether to include music segment
        writing_style: Writing style key
        user_timezone: IANA timezone string for date/time operations
        prompt_renderer: Renderer to track prompts for storage
        news_exclusions: Topics to exclude from news segment (not history or other segments)
        deep_dive_count: Number of stories to mark for deep dive research (0 = disabled)
    """
    rules = LENGTH_RULES[length_mode]
    target_duration_minutes = rules.target_duration_minutes
    target_word_count = rules.target_word_count

    settings = get_settings()

    if not settings.anthropic_api_key:
        raise ValueError("ANTHROPIC_API_KEY not configured")

    segment_display_names = get_segment_display_names()
    segment_names = [segment_display_names[s] for s in segment_order]
    segment_flow = " → ".join(segment_names) + " → Sign off"

    style_config = get_writing_style(writing_style)
    writing_style_instructions = style_config["prompt"]

    system_prompt = render_prompt(
        "script_writer_system.jinja2",
        writing_style_instructions=writing_style_instructions,
        segment_flow=segment_flow,
        include_music=include_music,
        news_exclusions=news_exclusions,
        deep_dive_count=deep_dive_count,
    )

    content_sections = []
    for segment_type in segment_order:
        if segment_type == SegmentType.NEWS and content.news:
            content_sections.append(content.news)
        elif segment_type == SegmentType.SPORTS and content.sports:
            content_sections.append(content.sports)
        elif segment_type == SegmentType.WEATHER and content.weather:
            content_sections.append(content.weather)
        elif segment_type == SegmentType.FUN:
            if content.fun:
                content_sections.append(content.fun)
            if content.market:
                content_sections.append(content.market)

    today = get_user_now(user_timezone)

    music_section = ""
    if include_music and content.music:
        music_section = content.music

    user_prompt = render_prompt(
        "script_writer_user.jinja2",
        target_duration_minutes=target_duration_minutes,
        target_word_count=target_word_count,
        date_formatted=today.strftime('%A, %B %d, %Y'),
        content_sections="\n".join(content_sections),
        music_section=music_section,
        segment_flow=segment_flow,
        include_music=include_music,
    )

    if prompt_renderer:
        prompt_renderer.add_prompt("script_system_prompt", system_prompt)
        prompt_renderer.add_prompt("script_user_prompt", user_prompt)

    # max_tokens covers Claude's thinking as well as the script itself.
    message = await get_claude_client().beta.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=16000,
        output_config={"effort": Effort.MEDIUM.value},
        betas=[FALLBACK_BETA],
        fallbacks=FALLBACKS,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    response_text = reply_text(message)

    # Some model nonsense robustness
    if "```json" in response_text:
        response_text = response_text.split("```json")[1].split("```")[0]
    elif "```" in response_text:
        response_text = response_text.split("```")[1].split("```")[0]

    script_data = json.loads(response_text.strip())
    segments = []
    for seg in script_data.get("segments", []):
        items = []
        for item in seg.get("items", []):
            deep_dive = None
            if item.get("deep_dive"):
                dd = item["deep_dive"]
                deep_dive = DeepDiveRequest(
                    topic=dd.get("topic", ""),
                    context=dd.get("context", ""),
                    url=dd.get("url"),
                )
            items.append(
                ScriptSegmentItem(
                    text=item.get("text", ""),
                    deep_dive=deep_dive,
                )
            )
        segments.append(
            ScriptSegment(
                type=seg.get("type", "unknown"),
                items=items,
            )
        )

    return segments

