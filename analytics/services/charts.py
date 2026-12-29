def build_activity_chart(labels, values):
    width = 720
    height = 260
    left = 45
    right = 20
    top = 20
    bottom = 45

    if not values:
        return None

    max_value = max(values) or 1
    chart_width = width - left - right
    chart_height = height - top - bottom

    points = []

    for index, value in enumerate(values):
        if len(values) == 1:
            x = left + chart_width / 2
        else:
            x = left + index * chart_width / (len(values) - 1)

        y = top + chart_height - value * chart_height / max_value

        points.append({
            "x": round(x, 2),
            "y": round(y, 2),
            "value": value,
            "label": labels[index],
            "show_label": (
                index == 0
                or index == len(values) - 1
                or index % max(1, len(values) // 5) == 0
            ),
        })

    return {
        "points": points,
        "polyline": " ".join(
            f'{point["x"]},{point["y"]}'
            for point in points
        ),
        "width": width,
        "height": height,
        "max_value": max_value,
    }


def build_result_chart(values):
    labels = [
        "Победы стороны 1",
        "Победы стороны 2",
        "Ничьи",
    ]

    total = sum(values)

    if total == 0:
        return []

    colors = ["#4caf50", "#4285f4", "#9e9e9e"]

    return [
        {
            "label": label,
            "value": value,
            "percentage": round(value / total * 100, 1),
            "color": color,
        }
        for label, value, color in zip(labels, values, colors)
    ]


def build_rating_chart(labels, values):
    if not values:
        return []

    max_value = max(values) or 1

    return [
        {
            "label": label,
            "value": round(value, 1),
            "width": round(value / max_value * 100, 1),
        }
        for label, value in zip(labels, values)
    ]