# Spark Structured Streaming and JDBC (Postgres)
#
# - no streaming source for JDBC: readStream.format("jdbc") does not work
# - no streaming sink for JDBC: writeStream.format("jdbc") does not work
# - solution: foreachBatch, it gives each batch as a normal (static) DataFrame,
#   so the usual batch .write.format("jdbc") works
#
# 1. start Postgres (from the repo root)
#   docker compose -f setup-kafka/docker-compose.yml up -d postgres
#
# 2. run this file: it creates the table public.cars
#
# 3. check the result: open psql in the rtjvm database
#   docker exec -it sparkstreaming-postgres psql -U docker -d rtjvm
#
#   psql           MySQL                what it does
#   \l             SHOW DATABASES;      list the databases
#   \c rtjvm       USE rtjvm;           switch database
#   \dt            SHOW TABLES;         list the tables
#   \d cars        DESCRIBE cars;       show the columns of a table
#   \dn            (no equivalent)      list the schemas
#   \x             \G (end of query)    show the rows vertically (again to turn off)
#   \?             help                 list the psql commands
#   \q             exit                 quit
#
#   SQL queries end with ";" (prompt "rtjvm-#" = not finished: add ";" or press Ctrl+C)
#     SELECT count(*) FROM cars;
#     SELECT * FROM cars LIMIT 5;
#   column names with capitals need double quotes
#     SELECT "Name", "Horsepower" FROM cars WHERE "Origin" = 'USA' LIMIT 5;

from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.types import (
    DoubleType,
    LongType,
    StringType,
    StructField,
    StructType,
)

# Postgres driver: not included in PySpark, downloaded on the first run
POSTGRES_PACKAGE: str = "org.postgresql:postgresql:42.7.4"

spark: SparkSession = (
    SparkSession.builder.appName("Integrating JDBC")
    .master("local[2]")
    .config("spark.jars.packages", POSTGRES_PACKAGE)
    .getOrCreate()
)

# less verbose logs
spark.sparkContext.setLogLevel("WARN")

# paths, from the repo root
ROOT: Path = Path(__file__).resolve().parents[1]
DATA: Path = ROOT / "data_stream"

# Postgres: port 5433 in setup-kafka/docker-compose.yml (default: 5432)
DRIVER: str = "org.postgresql.Driver"
URL: str = "jdbc:postgresql://localhost:5433/rtjvm"
USER: str = "docker"
PASSWORD: str = "docker"
TABLE: str = "public.cars"

cars_schema: StructType = StructType(
    [
        StructField("Name", StringType()),
        StructField("Miles_per_Gallon", DoubleType()),
        StructField("Cylinders", LongType()),
        StructField("Displacement", DoubleType()),
        StructField("Horsepower", LongType()),
        StructField("Weight_in_lbs", LongType()),
        StructField("Acceleration", DoubleType()),
        StructField("Year", StringType()),
        StructField("Origin", StringType()),
    ]
)


# called once per batch: batch_df is a normal (static) DataFrame, so .write works
def write_batch_to_postgres(batch_df: DataFrame, batch_id: int) -> None:
    print(f"Writing batch {batch_id}")
    (
        batch_df.write.format("jdbc")
        .option("driver", DRIVER)
        .option("url", URL)
        .option("user", USER)
        .option("password", PASSWORD)
        .option("dbtable", TABLE)
        # overwrite: each batch replaces the whole table ("append" to keep the old rows)
        .mode("overwrite")
        .save()
    )


# files -> Postgres
# there is no "jdbc" format for writeStream: use foreachBatch
def write_stream_to_postgres() -> None:
    cars_df: DataFrame = spark.readStream.schema(cars_schema).json(str(DATA / "cars"))

    # no checkpointLocation: temporary one, so each run reads all the files again
    (
        cars_df.writeStream.foreachBatch(write_batch_to_postgres)
        .trigger(availableNow=True)  # process the available files, then stop
        .start()
        .awaitTermination()
    )


if __name__ == "__main__":
    write_stream_to_postgres()
