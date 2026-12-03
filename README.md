# QueueLess

QueueLess is a Flask and SQLite queue management application for customers and service providers.

## Run locally

```powershell
cd Queue-Less-task-
python -m pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`.

## Use the application

1. Register a provider account and add a service and counter.
2. Register or log in with a separate customer account.
3. Join the service from the customer dashboard.
4. Call, serve, complete, skip, or recall tickets from the provider dashboard.

Customer and provider data is stored in `database/queueless.db`. The database and tables are initialized automatically at startup.