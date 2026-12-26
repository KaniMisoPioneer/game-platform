import csv

from django.http import HttpResponse
from django.utils import timezone

from .reports import get_player_report

from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    LongTable,
    TableStyle,
)

from django.utils import timezone

from game.models import Season


def export_players_pdf(season_id):
    season = Season.objects.get(pk=season_id)

    players = get_player_report(
        season_id=season_id,
        limit=10000,
    )

    font_path = Path("/usr/share/fonts/TTF/DejaVuSans.ttf")
    bold_font_path = Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf")

    if not font_path.exists() or not bold_font_path.exists():
        raise FileNotFoundError(
            "Не найдены шрифты DejaVuSans. "
            "Установите пакет ttf-dejavu."
        )

    if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DejaVu", str(font_path)))
        pdfmetrics.registerFont(
            TTFont("DejaVu-Bold", str(bold_font_path))
        )

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontName="DejaVu-Bold",
        fontSize=16,
        alignment=TA_CENTER,
    )

    normal_style = ParagraphStyle(
        "ReportNormal",
        parent=styles["Normal"],
        fontName="DejaVu",
        fontSize=9,
    )

    elements = [
        Paragraph("Отчёт по аналитике игроков", title_style),
        Spacer(1, 5 * mm),
        Paragraph(f"Сезон: {season.name}", normal_style),
        Paragraph(
            f"Дата формирования: "
            f"{timezone.localtime().strftime('%d.%m.%Y %H:%M')}",
            normal_style,
        ),
        Paragraph(
            f"Количество игроков: {len(players)}",
            normal_style,
        ),
        Spacer(1, 7 * mm),
    ]

    data = [[
        "Игрок",
        "Матчи",
        "Победы",
        "Поражения",
        "Ничьи",
        "Win rate (%)",
        "Среднее изменение рейтинга",
    ]]

    for player in players:
        data.append([
            str(player["username"]),
            str(player["matches_played"]),
            str(player["wins"]),
            str(player["losses"]),
            str(player["draws"]),
            (
                str(player["win_rate"])
                if player["win_rate"] is not None
                else "—"
            ),
            (
                str(player["avg_rating_change"])
                if player["avg_rating_change"] is not None
                else "—"
            ),
        ])

    table = LongTable(
        data,
        repeatRows=1,
        colWidths=[
            45 * mm,
            20 * mm,
            20 * mm,
            23 * mm,
            20 * mm,
            27 * mm,
            45 * mm,
        ],
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#263449")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "DejaVu-Bold"),
        ("FONTNAME", (0, 1), (-1, -1), "DejaVu"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("ALIGN", (1, 1), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
            colors.white,
            colors.HexColor("#edf1f5"),
        ]),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))

    elements.append(table)
    document.build(elements)

    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/pdf",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="player_analytics_{season_id}.pdf"'
    )

    return response


def export_players_csv(season_id):
    players = get_player_report(
        season_id=season_id,
        limit=10000,
    )

    response = HttpResponse(
        content_type="text/csv; charset=utf-8-sig"
    )
    response["Content-Disposition"] = (
        f'attachment; filename="player_analytics_{season_id}.csv"'
    )

    writer = csv.writer(response, delimiter=";")

    writer.writerow([
        "Игрок",
        "Матчи",
        "Победы",
        "Поражения",
        "Ничьи",
        "Win rate (%)",
        "Среднее изменение рейтинга",
    ])

    for player in players:
        writer.writerow([
            player["username"],
            player["matches_played"],
            player["wins"],
            player["losses"],
            player["draws"],
            player["win_rate"],
            player["avg_rating_change"],
        ])

    return response
