from lxml import html # xml parsing
import os
import pymysql # sql queries
import requests
import sys

# OTH includes
sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))) # ./../
from scripts import Shared
from oth_shared.notify_owner import notify_owner_discord
from scripts import Config

years_to_update = [] # can manually seed if necessary
playoffs_to_update = []
consolation_repairs = []

if len(sys.argv) == 1: # no arguments
    f = open(Config.config["website_srcroot"] + "scripts/WeekVars.txt", "r")
    year = int(f.readline().strip())
    week = int(f.readline().strip())

    years_to_update.append(year)
    if Shared.is_playoff_week(week, year):
        playoffs_to_update.append(year)
    f.close()
else:
    for arg in sys.argv[1:]:
        if len(arg) == 4:
            years_to_update.append(int(arg))
        elif len(arg) == 5 and arg[-1] == "p":
            playoffs_to_update.append(int(arg[:-1]))
        elif len(arg) == 5 and arg[-1] == "c":
            consolation_repairs.append(int(arg[:-1]))
        else:
            print("Invalid argument")
            quit()

def printHtml(root, depth):
    for n in range(0, depth):
        print(" ", end='')
    print(depth, end='')
    print(root.tag, root.get("class"), root.text)
    for child in root:
        printHtml(child, depth+1)

# More error-safe parseInt and parseFloat methods
def intP(str):
    if str == "":
        return 0
    return int(str)

def floatP(str):
    if str == "":
        return 0.0
    return float(str)

# Checks the standings pages of the given league and updates the datafile
def getStandings(leagueID, year):
    print("Regular Season:", leagueID, year)

    standingsURL = "https://www.fleaflicker.com/nhl/leagues/" + str(leagueID) + "?season=" + str(year)
    Shared.log_api_usage_telemetry("fleaflicker.com") # Hardcoded because not using my make_api_call method
    response = requests.get(standingsURL, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html"})
    root = html.document_fromstring(response.text)
    rows = root.cssselect(".table-striped")[0].findall("tr")
    champs = []
    for n in range(0, len(rows)):
        isChamp = len(rows[n].cssselect(".fa-trophy")) > 0

        if isChamp:
            teamID = rows[n].cssselect(".league-name")[0].findall("a")[0].get("href")
            if "?season" in teamID:
                teamID = teamID[(teamID.find("/teams/") + 7):teamID.find("?season")]
            else:
                teamID = teamID[(teamID.find("/teams/") + 7):]

            champs.append(teamID)

    # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
    #                                                             #
    #  Need some sort of error handling for if the HTML changes.  #
    #                                                             #
    # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

    leadersTabURL = "https://www.fleaflicker.com/nhl/leagues/" + str(leagueID) + "/leaders?season=" + str(year)
    Shared.log_api_usage_telemetry("fleaflicker.com") # Hardcoded because not using my make_api_call method
    response2 = requests.get(leadersTabURL, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html"})
    root2 = html.document_fromstring(response2.text)
    rows2 = root2.cssselect(".table-group")[0].findall("tr")
    coachRating = {}
    optimumPF = {}
    numrows = len(rows2)-1
    if numrows % 2 != 0:
        numrows += 1
    for n in range(0, numrows):
        teamID = rows2[n].cssselect(".league-name")[0].findall("a")[0].get("href")
        if "?season" in teamID:
            teamID = teamID[(teamID.find("/teams/") + 7):teamID.find("?season")]
        else:
            teamID = teamID[(teamID.find("/teams/") + 7):]

        try:
            val = rows2[n][10].text_content().replace(",","")

            optimumPF[teamID] = floatP(val.split("(")[0])
            coachRating[teamID] = floatP(val.split("(")[1][:-2])
        except:
            print("Trouble Finding Coach Rating")
            coachRating[teamID] = 0.0
            optimumPF[teamID] = 0.0

    all_teams = []

    standings = Shared.make_api_call(f"https://www.fleaflicker.com/api/FetchLeagueStandings?sport=NHL&league_id={leagueID}&season={year}")
    for team in standings["divisions"][0]["teams"]:
        team_id = str(team["id"])
        team_name = team["name"]
        team_name = team_name.replace("\u0027", "'") # convert unicode ' to ascii '

        user_id = 0
        if "owners" in team:
            user_id = str(team["owners"][0]["id"])
            user_name = team["owners"][0]["displayName"]
            if user_id == "591742":
                user_id = "157129" # override for rellek multiple accounts
            elif user_id == "698576":
                user_id = "1357398" # override for MWHazard multiple accounts
            elif user_id == "841649":
                user_id = "2267467" # override for dkpatrick multiple accounts

        # wins, losses, pointsFor, pointsAgainst, coachRating*, isChamp, ties
        record = team["recordOverall"]
        wins = record["wins"] if "wins" in record else 0
        losses = record["losses"] if "losses" in record else 0
        ties = record["ties"] if "ties" in record else 0

        points_for = team["pointsFor"]["value"] if "value" in team["pointsFor"] else 0
        points_against = team["pointsAgainst"]["value"] if "value" in team["pointsAgainst"] else 0

        # CR is stored above, but I should have enough info to figure it out
        # Should have enough info to get CR from, and isChamp I think I can figure out.
            # https://www.fleaflicker.com/api/FetchLeagueScoreboard?sport=NHL&league_id=12086&season=2020
            # https://www.fleaflicker.com/api/FetchLeagueBoxscore?sport=NHL&league_id=12086&fantasy_game_id=2579652&scoring_period=104
            # https://www.fleaflicker.com/api/FetchLeagueBoxscore?sport=NHL&league_id=12086&fantasy_game_id=2579653&scoring_period=108

        all_teams.append({"team_id": team_id, 
                          "team_name": team_name,
                          "user_id": user_id,
                          "user_name": user_name,
                          "wins": wins,
                          "losses": losses,
                          "points_for": points_for,
                          "points_against": points_against,
                          "coach_rating": coachRating[team_id],
                          "is_champ": team_id in champs,
                          "ties": ties})

    return all_teams

def getPlayoffs(league_id, year):
    print("Playoffs:", league_id, year)
    teams = {}

    base_scoreboard = Shared.make_api_call(f"https://www.fleaflicker.com/api/FetchLeagueScoreboard?sport=NHL&league_id={league_id}&season={year}")
    games_by_period = []
    for period in base_scoreboard["eligibleSchedulePeriods"][-3:]: # Playoffs should just be the last three weeks of the season
        # This scoreboard call gets the scoreboard from each week by using the starting day of the scoring period
        start = period["low"]["ordinal"]
        scoreboard = Shared.make_api_call(f"https://www.fleaflicker.com/api/FetchLeagueScoreboard?sport=NHL&league_id={league_id}&season={year}&scoring_period={start}")

        games = scoreboard.get("games", [])
        if not games:
            continue

        if not any(game.get("isPlayoffs") or game.get("isConsolation") for game in games):
            continue

        games_by_period.extend((period["ordinal"], game) for game in games if game.get("isFinalScore"))

    main_consolation_game_ids = set()
    if Shared.should_use_consolation_bracket(year):
        main_consolation_game_ids = Shared.get_main_consolation_game_ids(games_by_period)
        print(f"Main consolation games: {len(main_consolation_game_ids)}")

    for _, game in games_by_period:
        game_type = None
        if game.get("isPlayoffs"):
            game_type = "third_place" if game.get("isThirdPlaceGame") else "playoff"
        elif game.get("isConsolation") and str(game.get("id")) in main_consolation_game_ids:
            game_type = "consolation"

        if game_type is None:
            continue

        if not Shared.should_use_consolation_bracket(year) and game_type in ("third_place", "consolation"):
            continue

        away_id = str(game["away"]["id"])
        home_id = str(game["home"]["id"])
        away_seed = game["away"]["recordPostseason"]["rank"]
        home_seed = game["home"]["recordPostseason"]["rank"]

        if away_id not in teams:
            teams[away_id] = {"wins_playoff": None, "losses_playoff": None, "points_for_playoff": None, "points_against_playoff": None,
                              "wins_third_place": None, "losses_third_place": None, "points_for_third_place": None, "points_against_third_place": None,
                              "wins_consolation": None, "losses_consolation": None, "points_for_consolation": None, "points_against_consolation": None, "playoff_seed": away_seed}
        if home_id not in teams:
            teams[home_id] = {"wins_playoff": None, "losses_playoff": None, "points_for_playoff": None, "points_against_playoff": None,
                              "wins_third_place": None, "losses_third_place": None, "points_for_third_place": None, "points_against_third_place": None,
                              "wins_consolation": None, "losses_consolation": None, "points_for_consolation": None, "points_against_consolation": None, "playoff_seed": home_seed}

        # Initialize the bracket that this team is in to 0 if it hasn't been set yet
        for team_id in (away_id, home_id):
            for stat in ("wins_", "losses_", "points_for_", "points_against_"):
                stat_key = stat + game_type
                if teams[team_id][stat_key] is None:
                    teams[team_id][stat_key] = 0

        if game.get("homeResult") == "WIN":
            teams[home_id]["wins_" + game_type] += 1
            teams[away_id]["losses_" + game_type] += 1
        elif game.get("homeResult") == "LOSE":
            teams[away_id]["wins_" + game_type] += 1
            teams[home_id]["losses_" + game_type] += 1
        else:
            message = f"UpdateTables: Invalid playoff result for game {game.get('id')}: {game.get('homeResult')}"
            notify_owner_discord(message)
            raise ValueError(message)

        teams[away_id]["points_for_" + game_type] += round(game["awayScore"]["score"]["value"], 2)
        teams[away_id]["points_against_" + game_type] += round(game["homeScore"]["score"]["value"], 2)
        teams[home_id]["points_for_" + game_type] += round(game["homeScore"]["score"]["value"], 2)
        teams[home_id]["points_against_" + game_type] += round(game["awayScore"]["score"]["value"], 2)

    return teams

def getDraftOrder(league_id, year):
    response = requests.get("https://www.fleaflicker.com/api/FetchLeagueDraftBoard?league_id=" + str(league_id) + "&season=" + str(year) + "&sport=NHL", headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    return response.json()["draftOrder"]

if __name__ == "__main__":
    db = Shared.connect_to_database(charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor)
    cursor = db.cursor()

    for year in years_to_update:
        cursor.execute("SELECT * from Leagues where year=%s", (year,)) # queries for all leagues that year
        leagues = cursor.fetchall()
        for league in leagues:
            teams = getStandings(league["id"], league["year"])
            draft_order = getDraftOrder(league["id"], league["year"])
            for pick_num in range(len(draft_order)):
                id = draft_order[pick_num]["id"]
                for team in teams:
                    if team["team_id"] == str(id):
                        team["draft_position"] = pick_num + 1
                        break

            for next in teams:
                try:
                    if next["user_name"][-2] == "+":
                        next["user_name"] = next["user_name"][:-3] # elimites "+1" for managers with co-managers
                except:
                    print("Failed to trim co-managers")

                # TODO: This may be a dupe of the part in getStandings
                if str(next["user_id"]) == "591742":
                    next["user_id"] = 157129 # override for rellek multi accounts...
                elif str(next["user_id"]) == "698576":
                    next["user_id"] = 1357398 # override for MWHazard's old account
                elif str(next["user_id"]) == "841649":
                    next["user_id"] = 2267467 # override for dkpatrick multiple accounts

                cursor.execute("SELECT * from Teams where teamID = %s AND year = %s", (next["team_id"], year))
                data = cursor.fetchall()
                if len(data) == 0: # insert new team into table (should only happen once)
                    cursor.execute("INSERT into Teams (teamID, leagueID, ownerID, initialOwner, name, wins, losses, ties, pointsFor, pointsAgainst, coachRating, isChamp, currentWeekPF, PrevWeekPF, CurrOpp, matchupID, year, DraftPosition) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                                   (next["team_id"], league["id"], next["user_id"], next["user_id"], next["team_name"], next["wins"], next["losses"], next["ties"], next["points_for"], next["points_against"], next["coach_rating"], next["is_champ"], 0.0, 0.0, -1, -1, year, next["draft_position"]))
                elif len(data) == 1:
                    if intP(data[0]["ownerID"]) != intP(next["user_id"]) and intP(next["user_id"]) != 0:
                        cursor.execute("UPDATE Teams set ownerID=%s where teamID=%s AND year=%s", (next["user_id"], next["team_id"], year))

                    cursor.execute("UPDATE Teams set name=%s, wins=%s, losses=%s, ties=%s, pointsFor=%s, pointsAgainst=%s, coachRating=%s, isChamp=%s where teamID=%s AND year=%s", 
                                   (next["team_name"], next["wins"], next["losses"], next["ties"], next["points_for"], next["points_against"], next["coach_rating"], next["is_champ"], next["team_id"], year))
                else:
                    message = "UpdateTables:Error: more than one team matches teamID: " + str(next["team_id"])
                    notify_owner_discord(message)
                    raise Exception(message)

                # only update the user if there is actually another user
                if (next["user_id"] != 0):
                    cursor.execute("SELECT * from Users where FFid = %s", (next["user_id"],))
                    data = cursor.fetchall()
                    if len(data) == 0: # insert new user into table (should only happen once)
                        cursor.execute("INSERT into Users values (%s, %s, NULL)", (next["user_id"], next["user_name"]))
                    elif len(data) == 1:
                        cursor.execute("UPDATE Users set FFname=%s where FFid=%s", (next["user_name"], next["user_id"]))
                    else:
                        message = "UpdateTables: Error: more than one user matches userID: " + str(next["user_id"])
                        notify_owner_discord(message)
                        raise Exception(message)
    
    for year in playoffs_to_update:
        cursor.execute("SELECT * from Leagues where year=%s", (year,)) # queries for all leagues that year
        leagues = cursor.fetchall()
        for league in leagues:
            teams_post = getPlayoffs(league["id"], league["year"])
            for next_id in teams_post:
                stats = teams_post[next_id]
                cursor.execute("SELECT 1 from Teams where teamID=%s AND year=%s", (next_id, year))
                if cursor.fetchone() is None:
                    message = f"UpdateTables: Error: no Teams row matches teamID {next_id} in year {year}"
                    notify_owner_discord(message)
                    raise Exception(message)

                columns = list(stats.keys())
                set_clause = ", ".join([f"`{col}`=%s" for col in columns])
                values = list(stats.values()) + [next_id, year]
                cursor.execute(f"UPDATE Teams SET {set_clause} WHERE teamID=%s AND year=%s", tuple(values))

    db.commit()

    Shared.flush_telemetry()
    notify_owner_discord(
        f"UpdateTables completed successfully for standings years {years_to_update} and playoff years {playoffs_to_update}."
    )
