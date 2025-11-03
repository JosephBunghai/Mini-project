import mysql.connector

try:
    db = mysql.connector.connect(
        host="localhost",
        user="root",             # change if needed
        password="Joseph@47", # your actual MySQL password
        database="lpr_system"    # must match your DB name
    )
    print("✅ Connection Successful!")
    db.close()
except mysql.connector.Error as e:
    print("❌ Connection Failed!")
    print("Error details:", e)
