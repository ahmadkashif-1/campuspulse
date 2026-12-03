from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = PROJECT_ROOT / "CampusPulse_Executive_Pitch.pptx"

SLATE = "0F172A"
SLATE_LIGHT = "1E293B"
EMERALD = "059669"
EMERALD_LIGHT = "D1FAE5"
WHITE = "FFFFFF"
INK = "172033"
MUTED = "64748B"
PALE = "F1F5F9"


def _rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def _background(slide, color: str = SLATE) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = _rgb(color)


def _shape(slide, x: float, y: float, width: float, height: float, color: str, rounded: bool = True):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = _rgb(color)
    shape.line.fill.background()
    return shape


def _text(
    slide,
    value: str,
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    size: int = 14,
    color: str = WHITE,
    bold: bool = False,
    align=PP_ALIGN.LEFT,
    font: str = "Aptos",
):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(width), Inches(height))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = Inches(0.02)
    frame.margin_right = Inches(0.02)
    frame.margin_top = Inches(0.01)
    frame.margin_bottom = Inches(0.01)
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    paragraph.space_after = Pt(0)
    run = paragraph.add_run()
    run.text = value
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = _rgb(color)
    return box


def _footer(slide, number: int) -> None:
    _shape(slide, 0.65, 7.08, 12.03, 0.012, SLATE_LIGHT, rounded=False)
    _text(
        slide,
        "CAMPUSPULSE AI  |  INTERNATIONAL SCHOOL SHOWCASE",
        0.68,
        7.12,
        8.5,
        0.2,
        size=8,
        color="94A3B8",
        bold=True,
    )
    _text(slide, f"{number:02d} / 10", 11.5, 7.12, 1.15, 0.2, size=8, color="94A3B8", align=PP_ALIGN.RIGHT)


def _header(slide, eyebrow: str, title: str, subtitle: str | None = None) -> None:
    _text(slide, eyebrow.upper(), 0.72, 0.42, 11.8, 0.28, size=9, color="34D399", bold=True)
    _text(slide, title, 0.7, 0.78, 12.0, 0.55, size=27, bold=True, font="Aptos Display")
    if subtitle:
        _text(slide, subtitle, 0.72, 1.4, 11.8, 0.35, size=11, color="CBD5E1")


def _card(slide, x: float, y: float, width: float, height: float, title: str, detail: str = "", *, number: str | None = None):
    _shape(slide, x, y, width, height, WHITE)
    _shape(slide, x, y, 0.08, height, EMERALD, rounded=False)
    if number:
        _text(slide, number, x + width - 0.8, y + 0.16, 0.48, 0.25, size=9, color=EMERALD, bold=True, align=PP_ALIGN.RIGHT)
        title_y = y + 0.38
    else:
        title_y = y + 0.24
    title_height = 0.62 if number else 0.58
    _text(slide, title, x + 0.26, title_y, width - 0.52, title_height, size=16, color=INK, bold=True, font="Aptos Display")
    if detail:
        detail_y = title_y + title_height + 0.06
        detail_height = max(0.24, y + height - detail_y - 0.14)
        _text(slide, detail, x + 0.26, detail_y, width - 0.52, detail_height, size=10, color=MUTED)


def _workflow_slide(prs: Presentation, number: int, title: str, steps: list[tuple[str, str]]) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _background(slide)
    _header(slide, f"HOW IT WORKS  /  {number - 3:02d}", title)
    x0, gap, width, y, height = 0.68, 0.34, 2.82, 2.55, 2.35
    for index, (heading, detail) in enumerate(steps):
        x = x0 + index * (width + gap)
        _shape(slide, x, y, width, height, WHITE)
        _text(slide, f"{index + 1:02d}", x + 0.23, y + 0.22, 0.5, 0.3, size=10, color=EMERALD, bold=True)
        _text(slide, heading, x + 0.22, y + 0.72, width - 0.44, 0.72, size=16, color=INK, bold=True, font="Aptos Display")
        _text(slide, detail, x + 0.22, y + 1.52, width - 0.44, 0.48, size=10, color=MUTED)
        if index < len(steps) - 1:
            arrow = slide.shapes.add_shape(
                MSO_SHAPE.CHEVRON,
                Inches(x + width + 0.03),
                Inches(y + 1.03),
                Inches(0.28),
                Inches(0.5),
            )
            arrow.fill.solid()
            arrow.fill.fore_color.rgb = _rgb(EMERALD)
            arrow.line.fill.background()
    _footer(slide, number)


def build_deck(output_path: Path = OUTPUT_PATH) -> Path:
    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)
    presentation.core_properties.title = "CampusPulse AI Executive Pitch"
    presentation.core_properties.subject = "Autonomous school operations and parent engagement"
    presentation.core_properties.author = "CampusPulse"

    # 1. Title
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    _background(slide)
    _shape(slide, 0.68, 0.9, 0.1, 4.65, EMERALD, rounded=False)
    _shape(slide, 9.6, 0.0, 3.733, 7.5, SLATE_LIGHT, rounded=False)
    _shape(slide, 10.42, 1.25, 1.75, 1.75, EMERALD)
    _shape(slide, 10.93, 1.76, 0.72, 0.72, SLATE, rounded=False)
    _text(slide, "CampusPulse AI", 1.05, 1.3, 7.7, 0.4, size=12, color="34D399", bold=True)
    _text(slide, "The Autonomous Operating\nSystem for Modern Private Schools", 1.02, 2.0, 8.1, 1.7, size=32, bold=True, font="Aptos Display")
    _text(
        slide,
        "Zero Unattended Classes  \u2022  Instant Parent Alerts  \u2022  100% Custom-Fitted to Your School",
        1.06,
        4.05,
        7.95,
        0.75,
        size=13,
        color="CBD5E1",
    )
    _text(slide, "EXECUTIVE SCHOOL OPERATIONS", 1.06, 6.42, 6.0, 0.25, size=9, color="94A3B8", bold=True)
    _footer(slide, 1)

    # 2. The problem
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    _background(slide)
    _header(slide, "THE CHALLENGE", "The Daily Cost of Manual Operations", "Small delays compound across every school day.")
    problem_cards = [
        ("30-45 Mins Lost Every Morning", "Absence reshuffles consume leadership time."),
        ("Delayed Parent Awareness", "Families learn about absences too late."),
        ("Uncollected Fees & Paperwork", "Paper follow-ups slow school administration."),
    ]
    for index, (heading, detail) in enumerate(problem_cards):
        _card(slide, 0.7 + index * 4.2, 2.45, 3.82, 2.55, heading, detail, number=f"0{index + 1}")
    _footer(slide, 2)

    # 3. Unified platform
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    _background(slide)
    _header(slide, "THE SOLUTION", "One Unified AI Autopilot", "Four connected capabilities. One calm operating picture.")
    pillars = [
        ("Smart Rank-Based Proxy Engine", "Find the strongest available cover."),
        ("10-Second Mobile Attendance", "Check classrooms in moments."),
        ("Automated WhatsApp Parent Bot", "Draft timely, personalized messages."),
        ("Executive Principal Command Center", "See school operations at a glance."),
    ]
    for index, (heading, detail) in enumerate(pillars):
        x = 0.7 + (index % 2) * 6.0
        y = 2.15 + (index // 2) * 1.88
        _card(slide, x, y, 5.55, 1.52, heading, detail, number=f"0{index + 1}")
    _footer(slide, 3)

    # 4. Proxy workflow
    _workflow_slide(
        presentation,
        4,
        "Smart Teacher Substitution",
        [
            ("Teacher marked absent", "A principal starts the coverage plan."),
            ("AI ranks free specialists", "Subject, wing, stars, and workload."),
            ("Principal approves", "One click confirms the recommendation."),
            ("Timetable updates live", "Every role sees the approved teacher."),
        ],
    )

    # 5. Parent messaging workflow
    _workflow_slide(
        presentation,
        5,
        "Instant WhatsApp Safety & Engagement",
        [
            ("Mark attendance on mobile", "Teachers submit a quick class roster."),
            ("Draft absence, PTM, fee notices", "Personalized messages enter the queue."),
            ("Principal reviews every message", "Edit, approve, or dismiss drafts."),
            ("Deliver to parent WhatsApp", "Approved notices receive delivery receipts."),
        ],
    )

    # 6. Human approval
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    _background(slide)
    _header(slide, "HUMAN-IN-THE-LOOP CONTROL", "AI Drafts. The Principal Decides.", "Automation supports leadership; it never replaces it.")
    _card(slide, 0.72, 2.1, 5.72, 2.52, "AI drafts recommendations", "Ranks substitutes and prepares factual parent notices.")
    _card(slide, 6.88, 2.1, 5.72, 2.52, "Principal controls every action", "Approves schedules, edits messages, or dismisses drafts.")
    _shape(slide, 1.25, 5.18, 10.82, 0.78, EMERALD)
    _text(slide, "No schedule changes or messages leave without approval.", 1.5, 5.31, 10.3, 0.46, size=17, bold=True, align=PP_ALIGN.CENTER)
    _footer(slide, 6)

    # 7. Custom fit
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    _background(slide)
    _header(slide, "A FIT FOR YOUR CAMPUS", "Tailored 100% to Your Existing System", "Today's demo shows capabilities; onboarding maps your reality.")
    fit_cards = [
        ("Classes & sections", "Map every grade, section, and classroom."),
        ("Subjects & grading", "Align subjects, grading rules, and terms."),
        ("Fees & communication", "Configure billing cycles and family notices."),
        ("Data & timetable", "Import records and sync existing timetables."),
    ]
    for index, (heading, detail) in enumerate(fit_cards):
        x = 0.72 + (index % 2) * 6.05
        y = 2.08 + (index // 2) * 1.63
        _card(slide, x, y, 5.62, 1.34, heading, detail)
    _footer(slide, 7)

    # 8. ROI
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    _background(slide)
    _header(slide, "MEASURABLE SCHOOL ROI", "More Time for Teaching and Families", "Illustrative pilot targets; measure results on your campus.")
    metrics = [
        ("90%", "Faster morning proxy scheduling"),
        ("100%", "Same-day parent absence notification"),
        ("3x", "Faster fee and PTM follow-ups"),
        ("0", "Teacher training required"),
    ]
    for index, (metric, label) in enumerate(metrics):
        x = 0.7 + index * 3.18
        _shape(slide, x, 2.45, 2.85, 2.62, WHITE)
        _text(slide, metric, x + 0.18, 2.87, 2.49, 0.82, size=35, color=EMERALD, bold=True, align=PP_ALIGN.CENTER, font="Aptos Display")
        _text(slide, label, x + 0.28, 3.88, 2.29, 0.72, size=12, color=INK, bold=True, align=PP_ALIGN.CENTER)
    _text(slide, "Pilot goals are validated against your starting baseline.", 1.0, 5.58, 11.3, 0.35, size=10, color="CBD5E1", align=PP_ALIGN.CENTER)
    _footer(slide, 8)

    # 9. Rollout
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    _background(slide)
    _header(slide, "ZERO-RISK ROLLOUT", "Three Steps to a Live Campus Pilot", "Start with existing data. Prove value before expanding.")
    rollout = [
        ("Upload existing Excel or CSV lists", "1 DAY"),
        ("Custom branding and timetable sync", "2 DAYS"),
        ("Live fourteen-day campus pilot", "14 DAYS"),
    ]
    for index, (heading, duration) in enumerate(rollout):
        x = 0.72 + index * 4.15
        _shape(slide, x, 2.4, 3.75, 2.7, WHITE)
        _text(slide, f"STEP 0{index + 1}", x + 0.25, 2.72, 3.2, 0.3, size=10, color=EMERALD, bold=True)
        _text(slide, heading, x + 0.25, 3.2, 3.2, 0.95, size=17, color=INK, bold=True, font="Aptos Display")
        _text(slide, duration, x + 0.25, 4.4, 3.2, 0.35, size=11, color=MUTED, bold=True)
    _footer(slide, 9)

    # 10. Close
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    _background(slide)
    _text(slide, "LET'S SEE IT ON YOUR CAMPUS", 0.75, 0.62, 11.8, 0.35, size=10, color="34D399", bold=True)
    _text(slide, "Let's Run a Live 60-Second\nSimulation on Your Campus Data", 0.75, 1.22, 11.9, 1.35, size=29, bold=True, font="Aptos Display")
    _shape(slide, 0.76, 3.0, 7.55, 2.43, EMERALD)
    _text(slide, "Your school. Your data. Your decision.", 1.05, 3.69, 6.95, 0.65, size=20, bold=True, align=PP_ALIGN.CENTER, font="Aptos Display")
    _shape(slide, 8.75, 3.0, 3.84, 2.43, WHITE)
    for index, label in enumerate(("Contact Name", "Phone", "Email")):
        y = 3.28 + index * 0.65
        _text(slide, label, 9.08, y, 1.1, 0.27, size=9, color=MUTED, bold=True)
        _shape(slide, 10.15, y + 0.02, 2.08, 0.32, PALE)
    _text(slide, "CAMPUSPULSE AI  |  AUTONOMOUS SCHOOL OPERATIONS", 0.78, 6.42, 10.8, 0.25, size=9, color="94A3B8", bold=True)
    _footer(slide, 10)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(output_path)
    return output_path


def main() -> None:
    path = build_deck()
    print(f"Generated {path}")


if __name__ == "__main__":
    main()
