import argparse
import json
import os
import sys
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

# OTH includes
sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from scripts import Config, Shared
from oth_shared.notify_owner import notify_owner_discord

# Update a round's status string for the given week.
def update_round_status(cursor, year, week, status):
    if status == "completed":
        week_condition = "COALESCE(r.second_week, r.first_week) = %s"
        week_params = (week,)
    else:
        week_condition = "(r.first_week = %s OR r.second_week = %s)"
        week_params = (week, week)

    cursor.execute(
        f"""
        UPDATE OTHCupRounds AS r
        SET status = %s
        WHERE r.year = %s
          AND {week_condition}
          AND EXISTS (
              SELECT 1
              FROM OTHCupMatches AS m
              WHERE m.year = r.year
                AND m.stage = r.stage
                AND m.round = r.round_number
          )
        """,
        (status, year, *week_params),
    )

# Fetch the standings and match results calculated by the Node service.
def fetch_othcup_data(year):
    standings_url = f"http://127.0.0.1:8001/v2/othcup?{urlencode({'year': year})}"
    try:
        with urlopen(standings_url, timeout=30) as response:
            return json.load(response)
    except (URLError, TimeoutError, ValueError) as error:
        message = f"Could not load OTH Cup data for {year}: {error}"
        notify_owner_discord(message)
        print(message)
        raise

# Insert all pairings for a scheduled knockout round.
def create_round_matches(cursor, year, round_row, pairings, match_number_start):
    round_number = int(round_row[0])
    for index, (team_one_id, team_two_id) in enumerate(pairings):
        if team_one_id is None and team_two_id is None:
            continue
        match_type = "bye" if team_one_id is None or team_two_id is None else "game"
        cursor.execute(
            """
            INSERT INTO OTHCupMatches
                (year, stage, group_number, round, match_number, match_type, team_one_id, team_two_id)
            VALUES (%s, 'knockout', NULL, %s, %s, %s, %s, %s)
            """,
            (year, round_number, match_number_start + index, match_type, team_one_id, team_two_id),
        )

# Check whether every configured group-stage round has completed.
def is_group_stage_completed(cursor, year):
    cursor.execute(
        "SELECT COUNT(*), SUM(status = 'completed') FROM OTHCupRounds WHERE year = %s AND stage = 'group'",
        (year,),
    )
    total_rounds, completed_rounds = cursor.fetchone()
    return bool(total_rounds and total_rounds == completed_rounds)

# Check whether this tournament already has knockout seeds assigned.
def is_knockout_stage_seeded(cursor, year):
    cursor.execute(
        "SELECT COUNT(*) FROM OTHCupTeams WHERE year = %s AND knockout_seed IS NOT NULL",
        (year,),
    )
    return cursor.fetchone()[0] > 0

# Map a group's final place to its fixed slot in the 128-team crossover bracket.
def knockout_seed_for_group_finish(group_number, place):
    if not 1 <= group_number <= 32 or not 1 <= place <= 4:
        message = f"Unsupported OTH Cup group/place: {group_number}/{place}."
        notify_owner_discord(message)
        raise ValueError(message)

    group_block, group_position = divmod(group_number - 1, 4)
    seed_bases = (1, 35, 68, 98)
    place_offsets = (
        (0, 1, 3, 2),
        (0, 1, -1, -2),
        (0, -1, -3, -2),
        (0, -1, 1, 2),
    )
    return seed_bases[place - 1] + 4 * group_block + place_offsets[place - 1][group_position]

# Save the four qualifiers from each Node-ordered group into the static bracket.
def seed_knockout_teams(cursor, year, standings):
    tournament = standings["tournament"]
    num_groups = int(tournament["num_groups"] or 0)
    knockout_size = int(tournament["knockout_size"] or 0)
    if num_groups != 32 or knockout_size != 128 or len(standings["groups"]) != 32:
        message = f"Invalid OTH Cup seeding configuration for {year}: expected 32 groups and 128 knockout teams."
        notify_owner_discord(message)
        print(f"The static OTH Cup crossover requires 32 groups and 128 knockout teams; seeds were not assigned for {year}.")
        raise RuntimeError(message)

    seeded_count = 0
    for group in standings["groups"]:
        group_number = int(group["group_number"])
        group_teams = group["teams"]
        if len(group_teams) < 4:
            message = f"OTH Cup group {group_number} has fewer than four teams for {year}."
            notify_owner_discord(message)
            raise RuntimeError(message)
        for place, team in enumerate(group_teams[:4], start=1):
            seed = knockout_seed_for_group_finish(group_number, place)
            cursor.execute(
                "UPDATE OTHCupTeams SET knockout_seed = %s WHERE year = %s AND team_id = %s",
                (seed, year, team["team_id"]),
            )
            seeded_count += 1
    print(f"Assigned static crossover seeds to {seeded_count} OTH Cup teams for {year}.")

# Create this week's opening round or advance Node-resolved winners into it.
def create_next_knockout_round(cursor, year, week, cup_data):
    # Find only the knockout round scheduled to begin this week.
    cursor.execute(
        "SELECT round_number, first_week, second_week, status FROM OTHCupRounds WHERE year = %s AND stage = 'knockout' AND first_week = %s ORDER BY round_number LIMIT 1",
        (year, week),
    )
    round_row = cursor.fetchone()
    if not round_row:
        return

    round_number = int(round_row[0])
    # Seed and pair the opening round directly from the fixed bracket order.
    if round_number == 1:
        cursor.execute("SELECT team_id, knockout_seed FROM OTHCupTeams WHERE year = %s AND knockout_seed IS NOT NULL ORDER BY knockout_seed", (year,))
        teams_by_seed = {int(seed): int(team_id) for team_id, seed in cursor.fetchall()}
        if not teams_by_seed:
            return
        seeds = [int(seed) for seed in cup_data["knockout_seed_order"]]
        if len(seeds) < 2:
            return
        pairings = [(teams_by_seed.get(seeds[index]), teams_by_seed.get(seeds[index + 1])) for index in range(0, len(seeds), 2)]
        create_round_matches(cursor, year, round_row, pairings, 1)
        return

    # Later rounds require a completed previous round.
    previous_round_number = round_number - 1
    cursor.execute(
        "SELECT status FROM OTHCupRounds WHERE year = %s AND stage = 'knockout' AND round_number = %s",
        (year, previous_round_number),
    )
    previous_round = cursor.fetchone()
    if not previous_round or previous_round[0] != "completed":
        return

    # Use Node's bracket-ordered match results as the authoritative winners.
    previous_round_data = next(
        (round_data for round_data in cup_data["knockout_rounds"] if int(round_data["round_number"]) == previous_round_number),
        None,
    )
    previous_matches = previous_round_data["matches"] if previous_round_data else []
    advancing = [
        int(match["winner_team_id"]) if match.get("winner_team_id") is not None else None
        for match in previous_matches
    ]
    if not advancing or any(team_id is None for team_id in advancing):
        if any(match.get("is_tie") for match in previous_matches):
            message = f"Cannot create OTH Cup knockout round {round_number}; a previous match is tied."
            notify_owner_discord(message)
            print(message)
            return
        message = f"Cannot create OTH Cup knockout round {round_number}; a previous match has no resolved winner."
        notify_owner_discord(message)
        print(message)
        return

    # Pair consecutive winners and insert the current week's scheduled round.
    pairings = [(advancing[position], advancing[position + 1] if position + 1 < len(advancing) else None) for position in range(0, len(advancing), 2)]
    cursor.execute("SELECT COALESCE(MAX(match_number), 0) FROM OTHCupMatches WHERE year = %s AND stage = 'knockout'", (year,))
    match_number_start = int(cursor.fetchone()[0]) + 1
    create_round_matches(cursor, year, round_row, pairings, match_number_start)

# Apply weekly statuses, seed completed group play, and create a ready knockout round.
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("year", nargs="?", type=int)
    parser.add_argument("week", nargs="?", type=int)
    args = parser.parse_args()
    if args.year is None and args.week is None:
        year, week = Shared.get_week_vars()
    elif args.year is not None and args.week is not None:
        year, week = args.year, args.week
    else:
        parser.error("year and week must be provided together")

    db = Shared.connect_to_database()
    try:
        with db.cursor() as cursor:
            if week > 1:
                update_round_status(cursor, year, week - 1, "completed")
            if is_group_stage_completed(cursor, year):
                cup_data = fetch_othcup_data(year)
                if not is_knockout_stage_seeded(cursor, year):
                    seed_knockout_teams(cursor, year, cup_data)

                create_next_knockout_round(cursor, year, week, cup_data)
            update_round_status(cursor, year, week, "in progress")
        db.commit()
        notify_owner_discord(f"UpdateOTHCup completed successfully for {year}, week {week}.")
    finally:
        db.close()

if __name__ == "__main__":
    main()
