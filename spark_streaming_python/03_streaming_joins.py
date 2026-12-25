# Before running the examples, open another terminal and run:
#   nc -lk 12345
# join_stream_with_stream also needs a second one, in its own terminal:
#   nc -lk 12346
# without them Spark fails with "Connection refused"
#
# then send JSON lines, e.g.
#   bands, port 12345:          {"id":1,"name":"AC/DC","hometown":"Sydney","year":1973}
#   guitar players, port 12346: {"id":1,"name":"Angus Young","guitars":[1],"band":1}

from pathlib import Path

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql.functions import col, from_json
from pyspark.sql.types import StructType

spark: SparkSession = (
    SparkSession.builder.appName("Streaming Joins").master("local[2]").getOrCreate()
)

# repo root -> data_stream/
DATA: Path = Path(__file__).resolve().parents[1] / "data_stream"

# inferSchema is ignored by the JSON reader (the schema is always inferred)
guitar_players: DataFrame = spark.read.json(str(DATA / "guitarPlayers"))
guitars: DataFrame = spark.read.json(str(DATA / "guitars"))
bands: DataFrame = spark.read.json(str(DATA / "bands"))

# joining static DFs
join_condition: Column = guitar_players["band"] == bands["id"]
guitarists_bands: DataFrame = guitar_players.join(bands, join_condition, "inner")
bands_schema: StructType = bands.schema


def join_stream_with_static() -> None:
    streamed_bands_df: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12345)
        .load()  # a DF with a single column "value" of type String
        .select(from_json(col("value"), bands_schema).alias("band"))
        .selectExpr(
            "band.id as id",
            "band.name as name",
            "band.hometown as hometown",
            "band.year as year",
        )
    )

    # join happens PER BATCH
    streamed_bands_guitarists_df: DataFrame = streamed_bands_df.join(
        guitar_players, guitar_players["band"] == streamed_bands_df["id"], "inner"
    )

    # restricted joins:
    # - stream joining with static: RIGHT outer join/full outer join/right_semi not permitted
    # - static joining with streaming: LEFT outer join/full/left_semi not permitted

    (
        streamed_bands_guitarists_df.writeStream.format("console")
        .outputMode("append")
        .start()
        .awaitTermination()
    )


# since Spark 2.3 we have stream vs stream joins
def join_stream_with_stream() -> None:
    streamed_bands_df: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12345)
        .load()  # a DF with a single column "value" of type String
        .select(from_json(col("value"), bands_schema).alias("band"))
        .selectExpr(
            "band.id as id",
            "band.name as name",
            "band.hometown as hometown",
            "band.year as year",
        )
    )

    streamed_guitarists_df: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12346)
        .load()
        .select(from_json(col("value"), guitar_players.schema).alias("guitar_player"))
        .selectExpr(
            "guitar_player.id as id",
            "guitar_player.name as name",
            "guitar_player.guitars as guitars",
            "guitar_player.band as band",
        )
    )

    # join stream with stream
    streamed_join: DataFrame = streamed_bands_df.join(
        streamed_guitarists_df,
        streamed_guitarists_df["band"] == streamed_bands_df["id"],
    )

    # - inner joins are supported
    # - left/right outer joins ARE supported, but MUST have watermarks
    # - full outer joins ARE supported since Spark 3.1, but MUST have watermarks

    (
        streamed_join.writeStream.format("console")
        .outputMode("append")  # only append supported for stream vs stream join
        .start()
        .awaitTermination()
    )


if __name__ == "__main__":
    join_stream_with_stream()
    # join_stream_with_static()
