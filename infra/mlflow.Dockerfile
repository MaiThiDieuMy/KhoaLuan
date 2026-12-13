FROM python:3.12-slim
# MLflow 2.20 imports pool APIs removed by SQLAlchemy 2.1.  Keep its database
# client on the compatible 2.0 line used by the application.
RUN pip install --no-cache-dir mlflow==2.20.0 SQLAlchemy==2.0.38 psycopg2-binary==2.9.10 boto3==1.36.10
EXPOSE 5000
ENTRYPOINT ["mlflow"]
