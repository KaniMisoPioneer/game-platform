from decimal import Decimal

import trueskill


env = trueskill.TrueSkill(
    mu=1500,
    sigma=250,
    beta=125,
    tau=2.5,
    draw_probability=0.1
)


def calculate_match_ratings(participants, winner_side):
    if winner_side not in (1, 2, None):
        raise ValueError("winner_side должен быть 1, 2 или None")

    participants = list(participants)

    if len(participants) != 10:
        raise ValueError("В матче должно быть ровно 10 участников")

    teams = {1: [], 2: []}

    for participant in participants:
        if participant.side_number not in teams:
            raise ValueError("Некорректный номер стороны")

        if participant.rating_mu_before is None or participant.rating_sigma_before is None:
            raise ValueError("У участника отсутствует исходный рейтинг")

        if participant.player_id in [
            item.player_id for team in teams.values() for item in team
        ]:
            raise ValueError("Игрок не может участвовать в матче дважды")

        teams[participant.side_number].append(participant)

    if len(teams[1]) != 5 or len(teams[2]) != 5:
        raise ValueError("В каждой стороне должно быть ровно 5 игроков")

    rating_groups = [
        [
            env.create_rating(
                mu=float(p.rating_mu_before),
                sigma=float(p.rating_sigma_before)
            )
            for p in teams[side]
        ]
        for side in (1, 2)
    ]

    if winner_side is None:
        ranks = [0, 0]
    elif winner_side == 1:
        ranks = [0, 1]
    else:
        ranks = [1, 0]

    updated_groups = env.rate(rating_groups, ranks=ranks)

    result = {}

    for side, updated_team in zip((1, 2), updated_groups):
        for participant, rating in zip(teams[side], updated_team):
            result[participant.player_id] = (
                Decimal(str(rating.mu)).quantize(Decimal("0.001")),
                Decimal(str(rating.sigma)).quantize(Decimal("0.001"))
            )

    return result
