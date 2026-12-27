# Spark Structured Streaming and MongoDB
#
# - the MongoDB connector has a streaming sink: writeStream.format("mongodb") works directly
# - foreachBatch also works: useful for custom logic on each batch
#   (several collections, conditions...)
#
# 1. start MongoDB (from the repo root)
#   docker compose -f setup-kafka/docker-compose.yml up -d mongodb
#
# 2. run this file: it creates the database rtjvm and the collection cars (Ctrl+C to stop)
#
# 3. check the result: open mongosh in the rtjvm database
#   docker exec -it sparkstreaming-mongodb mongosh rtjvm
#
#   mongosh                    MySQL                        what it does
#   show dbs                   SHOW DATABASES;              list the databases
#   use rtjvm                  USE rtjvm;                   switch database
#   show collections           SHOW TABLES;                 list the collections
#   db.cars.findOne()          DESCRIBE cars; (closest)     show one document, to see its fields
#   db.cars.countDocuments()   SELECT count(*) FROM cars;   count the documents
#   db.cars.find().limit(5)    SELECT * FROM cars LIMIT 5;  show 5 documents
#   db.cars.drop()             DROP TABLE cars;             delete the collection, no undo
#   help                       help                         list the mongosh commands
#   exit                       exit                         quit
#
#   names are case-sensitive: "Name" and "name" are two different fields
#     SELECT Name, Horsepower FROM cars WHERE Origin = 'USA' LIMIT 5;
#     db.cars.find({ Origin: "USA" }, { Name: 1, Horsepower: 1, _id: 0 }).limit(5)
#
#   more commands in enough_mongodb.md

from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.types import (
    DoubleType,
    LongType,
    StringType,
    StructField,
    StructType,
)

# MongoDB connector: not included in PySpark, downloaded on the first run
# - same Scala version as PySpark: 2.12 for PySpark 3.x
MONGO_PACKAGE: str = "org.mongodb.spark:mongo-spark-connector_2.12:10.4.0"

spark: SparkSession = (
    SparkSession.builder.appName("Integrating MongoDB")
    .master("local[2]")
    .config("spark.jars.packages", MONGO_PACKAGE)
    .getOrCreate()
)

# less verbose logs
spark.sparkContext.setLogLevel("WARN")

# paths, from the repo root
ROOT: Path = Path(__file__).resolve().parents[1]
DATA: Path = ROOT / "data_stream"
CHECKPOINTS: Path = ROOT / "checkpoints"

# MongoDB: port 27017 in setup-kafka/docker-compose.yml
MONGO_URI: str = "mongodb://localhost:27017"
DATABASE: str = "rtjvm"
COLLECTION: str = "cars"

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


# files -> MongoDB, directly with writeStream
def write_stream_to_mongodb() -> None:
    cars_df: DataFrame = spark.readStream.schema(cars_schema).json(str(DATA / "cars"))

    # checkpointLocation: remembers which files were already sent
    # (delete the folder to send them again, this adds the cars a second time)
    (
        cars_df.writeStream.format("mongodb")
        .option("connection.uri", MONGO_URI)
        .option("database", DATABASE)
        .option("collection", COLLECTION)
        .option("checkpointLocation", str(CHECKPOINTS / "write_stream_to_mongodb"))
        .outputMode("append")
        .start()
        .awaitTermination()
    )


# called once per batch: batch_df is a normal (static) DataFrame, so .write works
def write_batch_to_mongodb(batch_df: DataFrame, batch_id: int) -> None:
    print(f"Writing batch {batch_id}")
    (
        batch_df.write.format("mongodb")
        .option("connection.uri", MONGO_URI)
        .option("database", DATABASE)
        .option("collection", COLLECTION)
        .mode("append")
        .save()
    )


# files -> MongoDB, with foreachBatch
def write_stream_with_foreach_batch() -> None:
    cars_df: DataFrame = spark.readStream.schema(cars_schema).json(str(DATA / "cars"))

    # with "append", the checkpoint avoids adding the same cars at each run
    (
        cars_df.writeStream.foreachBatch(write_batch_to_mongodb)
        .option("checkpointLocation", str(CHECKPOINTS / "write_stream_with_foreach_batch"))
        .start()
        .awaitTermination()
    )


if __name__ == "__main__":
    write_stream_to_mongodb()
    # write_stream_with_foreach_batch()
