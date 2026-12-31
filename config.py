
import os
from dotenv import load_dotenv

# Load environment variables from the .env file
load_dotenv()

# MySQL database configuration
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "database": os.getenv("DB_NAME")
}
