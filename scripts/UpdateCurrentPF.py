# Python Includes
from filelock import FileLock, Timeout
import os
import pymysql # sql queries
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# OTH includes
sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))) # ./../
from scripts.Shared import *
from scripts import Config

LOCKFILE = f"{Config.config['website_srcroot']}scripts/UpdateCurrentPF.lock"
TIMESTAMP = f"{Config.config['website_srcroot']}scripts/UpdateCurrentPF.timestamp"
ACTIVE_COOLDOWN = 30
INACTIVE_COOLDOWN = 60 * 60

def get_active_game_window(now):
    scoreboard = make_api_call("https://api-web.nhle.com/v1/scoreboard/now")
    if not scoreboard:
        return False

    nhl_date = now.astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat()
    start_times = []
    for date_games in scoreboard.get("gamesByDate", []):
        if date_games.get("date") != nhl_date:
            continue
        for game in date_games.get("games", []):
            start_time = game.get("startTimeUTC")
            if start_time:
                start_times.append(datetime.fromisoformat(start_time.replace("Z", "+00:00")))

    if not start_times:
        return False

    window_start = min(start_times)
    window_end = max(start_times) + timedelta(hours=4)
    return window_start <= now <= window_end

def updateCurrentPF(league, year):
    # Track which teams in this division we've updated, because for playoffs, teams on bye don't show up in FetchLeagueScoreboard
    tracked = []

    # "Week" is really "Day" for the scoreboard, but FF is really weird.
    # Using the Monday of each matchup week works for this.
    scores = make_api_call(f"https://www.fleaflicker.com/api/FetchLeagueScoreboard?sport=NHL&league_id={league}&season={year}")
    if scores == {}:
        return
    day = 0
    for schedule_period in scores["eligibleSchedulePeriods"]:
        if schedule_period["ordinal"] == week:
            day = schedule_period["low"]["ordinal"]
            break

    # Season over, or this week doesn't exist. Exit and zero out this league
    if day == 0:
        # print(f"Week {week} does not exist in {league}")
        cursor.execute("UPDATE Teams set currentWeekPF=0.0, CurrOpp=NULL, matchupID=NULL where leagueID=%s and year=%s", (league, year))
        return

    # Call it again for the week based on our current week
    scores = make_api_call(f"https://www.fleaflicker.com/api/FetchLeagueScoreboard?sport=NHL&league_id={league}&season={year}&scoring_period={day}")

    for game in scores["games"]:
        matchup_id = game["id"]
        away_id = game["away"]["id"]
        away_score = game["awayScore"]["score"]["formatted"]
        home_id = game["home"]["id"]
        home_score = game["homeScore"]["score"]["formatted"]

        tracked.append(str(away_id))
        tracked.append(str(home_id))

        cursor.execute("UPDATE Teams set currentWeekPF=%s, CurrOpp=%s, matchupID=%s where teamID=%s AND year=%s", (away_score, home_id, matchup_id, away_id, year))
        cursor.execute("UPDATE Teams set currentWeekPF=%s, CurrOpp=%s, matchupID=%s where teamID=%s AND year=%s", (home_score, away_id, matchup_id, home_id, year))

    # Reset teams on bye to 0.0 points with null opponent and matchup id
    if len(tracked) < 14:
        placeholders = ",".join(["%s"] * len(tracked))
        cursor.execute(f"UPDATE Teams set currentWeekPF=0.0, CurrOpp=NULL, matchupID=NULL where leagueID=%s and year=%s and teamID NOT IN ({placeholders})", (league, year, *tracked))

try:
    with FileLock(LOCKFILE, timeout=0):
        now = datetime.now(timezone.utc)
        now_timestamp = now.timestamp()
        active_game_window = get_active_game_window(now)
        flush_telemetry()

        if not active_game_window:
            try:
                with open(TIMESTAMP, "r") as f:
                    last_run = int(f.readline().strip())
            except (OSError, ValueError):
                last_run = 0

            elapsed = now_timestamp - last_run
            if elapsed < INACTIVE_COOLDOWN:
                print(f"No NHL games are in the active window. Last run was {int(elapsed)} seconds ago; exiting.")
            else:
                print("No NHL games are in the active window. Exiting.")
            quit()

        try:
            with open(TIMESTAMP, "r") as f:
                last_run = int(f.readline().strip())
        except (OSError, ValueError):
            last_run = 0

        # Skip if the script has run too recently
        elapsed = now_timestamp - last_run
        if elapsed < ACTIVE_COOLDOWN:
            print(f"Last run was {int(elapsed)} seconds ago. Exiting.")
            quit()

        years_to_update = [] # Can manually seed if necessary

        year, week = get_week_vars()
        years_to_update.append(year)

        db = connect_to_database(cursorclass=pymysql.cursors.DictCursor)
        cursor = db.cursor()

        for year in years_to_update:
            for league in get_leagues_from_database(year):
                # print(f"Updating {league}")
                updateCurrentPF(league["id"], league["year"])

        db.commit()

        flush_telemetry()

        with open(TIMESTAMP, "w") as f:
            f.write(str(int(now_timestamp)))
except Timeout:
    print("UpdateCurrentPF is already running. Exiting.")
