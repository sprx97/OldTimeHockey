# Python Includes
import os
import pymysql # sql queries
import sys

# OTH includes
sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))) # ./../
from scripts.Shared import *
from scripts import Config

db = connect_to_database(cursorclass=pymysql.cursors.DictCursor)
cursor = db.cursor()

TELEM_RETAIN_DAYS = 90
cursor.execute("DELETE FROM ApiUsageTelemetry WHERE time_bucket < NOW() - INTERVAL %s DAY", (TELEM_RETAIN_DAYS,))

db.commit()
