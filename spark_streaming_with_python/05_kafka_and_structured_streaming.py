# 1. start Kafka (from the repo root)
#   docker compose -f setup-kafka/docker-compose.yml up -d
#
# 2. enter the container with bash
#   docker exec -it sparkstreaming-kafka bash
#
# 3. inside the bash (Ctrl+C to stop a command, exit to leave)
#   create the topic
#     /bin/kafka-topics --create --bootstrap-server localhost:9094 --replication-factor 1 --partitions 1 --topic cars
#   send messages by hand
#     /bin/kafka-console-producer --bootstrap-server localhost:9094 --topic cars
#   read all the messages
#     /bin/kafka-console-consumer --bootstrap-server localhost:9094 --topic cars --from-beginning
#   delete the topic
#     /bin/kafka-topics --delete --bootstrap-server localhost:9094 --topic cars
#
# 4. run this file: start read_from_kafka before sending messages (it only shows new ones)

from pathlib import Path

import pyspark
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.functions import col, expr, struct, to_json
from pyspark.sql.types import (
    DoubleType,
    LongType,
    StringType,
    StructField,
    StructType,
)

# Kafka connector: not included in PySpark, downloaded on the first run
# - same version as PySpark
# - same Scala version as PySpark: 2.12 for PySpark 3.x, 2.13 for PySpark 4.x
SCALA_VERSION: str = "2.12" if pyspark.__version__.startswith("3.") else "2.13"
KAFKA_PACKAGE: str = (
    f"org.apache.spark:spark-sql-kafka-0-10_{SCALA_VERSION}:{pyspark.__version__}"
)

spark: SparkSession = (
    SparkSession.builder.appName("Integrating Kafka")
    .master("local[2]")
    .config("spark.jars.packages", KAFKA_PACKAGE)
    .getOrCreate()
)

# less verbose logs
spark.sparkContext.setLogLevel("WARN")

# paths, from the repo root
ROOT: Path = Path(__file__).resolve().parents[1]
DATA: Path = ROOT / "data_stream"
CHECKPOINTS: Path = ROOT / "checkpoints"

# Kafka: port 9094 in setup-kafka/docker-compose.yml (default: 9092)
KAFKA_SERVERS: str = "localhost:9094"
TOPIC: str = "cars"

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


# Kafka -> console
def read_from_kafka() -> None:
    # Kafka always returns: key, value, topic, partition, offset, timestamp, timestampType
    # (fixed schema, given by Spark: nothing to define)
    kafka_df: DataFrame = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", KAFKA_SERVERS)
        .option("subscribe", TOPIC)
        .option("startingOffsets", "earliest")  # to also read the old messages
        .load()
    )

    # key and value arrive as bytes: cast them to string to read them
    (
        kafka_df.withColumn("key", expr("cast(key as string)"))
        .withColumn("value", expr("cast(value as string)"))
        # kafka_df
        .writeStream.format("console")
        .option("truncate", "false")  # show the full text
        .option("numRows", 1000000)
        .outputMode("append")
        .start()
        .awaitTermination()
    )


# files -> Kafka, value = the car name
def write_to_kafka() -> None:
    cars_df: DataFrame = spark.readStream.schema(cars_schema).json(str(DATA / "cars"))

    cars_df.writeStream.format("console").option("truncate", "false").outputMode(
        "append"
    ).start()

    # Kafka needs a "value" column (string or bytes), "key" is optional
    cars_kafka_df: DataFrame = cars_df.selectExpr("upper(Name) as key", "Name as value")

    # checkpointLocation: required to write to Kafka
    # - remembers which files were already sent (delete the folder to send them again)
    # - one folder per query, never shared
    (
        cars_kafka_df.writeStream.format("kafka")
        .option("kafka.bootstrap.servers", KAFKA_SERVERS)
        .option("topic", TOPIC)
        .option("checkpointLocation", str(CHECKPOINTS / "write_to_kafka"))
        .start()
        .awaitTermination()
    )


# Exercise: files -> Kafka, value = the car as JSON
def write_cars_to_kafka() -> None:
    cars_df: DataFrame = spark.readStream.schema(cars_schema).json(str(DATA / "cars"))

    # struct: groups the columns into one
    # to_json: turns it into a JSON string (the opposite of from_json)
    cars_json_kafka_df: DataFrame = cars_df.select(
        col("Name").alias("key"),
        to_json(struct(col("Name"), col("Horsepower"), col("Origin"))).alias("value"),
    )

    (
        cars_json_kafka_df.writeStream.format("kafka")
        .option("kafka.bootstrap.servers", KAFKA_SERVERS)
        .option("topic", TOPIC)
        .option("checkpointLocation", str(CHECKPOINTS / "write_cars_to_kafka"))
        .start()
        .awaitTermination()
    )

    cars_json_kafka_df.foreach(lambda row: print(row))


def write_cars_to_kafka_2() -> None:
    # value: the car as JSON, with these 9 columns
    cars_df: DataFrame = (
        spark.readStream.schema(cars_schema)
        .json(str(DATA / "cars"))
        .select(
            expr("replace(Name, ' ', '_')").alias("key"),
            to_json(
                struct(
                    col("Name"),
                    col("Miles_per_Gallon"),
                    col("Cylinders"),
                    col("Displacement"),
                    col("Horsepower"),
                    col("Weight_in_lbs"),
                    col("Acceleration"),
                    col("Year"),
                    col("Origin"),
                )
            ).alias("value"),
        )
    )

    cars_df.writeStream.format("console").option("truncate", False).start()

    (
        cars_df.writeStream.format("kafka")
        .option("kafka.bootstrap.servers", KAFKA_SERVERS)
        .option("topic", TOPIC)
        .option("checkpointLocation", str(CHECKPOINTS / "write_cars_to_kafka_2"))
        .start()
        .awaitTermination()
    )


if __name__ == "__main__":
    # write_to_kafka()
    # read_from_kafka()
    # write_cars_to_kafka()
    write_cars_to_kafka_2()
