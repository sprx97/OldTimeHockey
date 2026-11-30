import os
import sys

# Import our config file
sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))) # ./../
from scripts import Config, Shared

f = open(Config.config["website_srcroot"] + "scripts/WeekVars.txt", "r")
year = int(f.readline().strip())
week = int(f.readline().strip())
f.close()

week += 1
f = open(Config.config["website_srcroot"] + "scripts/WeekVars.txt", "w")
f.write(str(year) + "\n")
f.write(str(week) + "\n")
f.close()

db = Shared.connect_to_database()
cursor = db.cursor()
cursor.execute("UPDATE Teams SET PrevWeekPF=currentWeekPF")
db.commit()
