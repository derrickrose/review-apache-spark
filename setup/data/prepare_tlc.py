"""Normalize raw TLC yellow files into one typed Parquet table, optionally scaled up (plan §3).

Raw monthly files drift in types/casing across years, so every file is read separately and
cast to one explicit schema before union. Scale-up replicates rows with a `copy_id` and shifts
timestamps by `copy_id` years, so the location-key distribution (natural skew) is preserved while
time-based labs (windows, sort, partition pruning) see distinct dates at 100–500 GB.

    spark-submit prepare_tlc.py --src s3a://lake/raw/tlc/yellow --dst s3a://lake/tlc/yellow --copies 1
"""
import argparse

from pyspark.sql import SparkSession, functions as F, types as T

SCHEMA = [
    ("VendorID", T.IntegerType()),
    ("tpep_pickup_datetime", T.TimestampNTZType()),
    ("tpep_dropoff_datetime", T.TimestampNTZType()),
    ("passenger_count", T.IntegerType()),
    ("trip_distance", T.DoubleType()),
    ("PULocationID", T.IntegerType()),
    ("DOLocationID", T.IntegerType()),
    ("payment_type", T.IntegerType()),
    ("fare_amount", T.DoubleType()),
    ("tip_amount", T.DoubleType()),
    ("total_amount", T.DoubleType()),
]


def normalize(df):
    cols = {c.lower(): c for c in df.columns}
    out = []
    for name, typ in SCHEMA:
        src = cols.get(name.lower())
        out.append((F.col(src) if src else F.lit(None)).cast(typ).alias(name))
    return df.select(*out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--copies", type=int, default=1, help="scale-up factor (1 = no replication)")
    a = ap.parse_args()

    spark = SparkSession.builder.appName("prepare_tlc").getOrCreate()
    jvm_path = spark._jvm.org.apache.hadoop.fs.Path(a.src)
    fs = jvm_path.getFileSystem(spark._jsc.hadoopConfiguration())
    files = sorted(s.getPath().toString() for s in fs.listStatus(jvm_path) if s.getPath().getName().endswith(".parquet"))

    df = None
    for f in files:
        part = normalize(spark.read.parquet(f))
        df = part if df is None else df.unionByName(part)

    if a.copies > 1:
        df = (df.crossJoin(spark.range(a.copies).withColumnRenamed("id", "copy_id"))
                .withColumn("tpep_pickup_datetime", F.col("tpep_pickup_datetime") + F.make_interval(F.col("copy_id").cast("int")))
                .withColumn("tpep_dropoff_datetime", F.col("tpep_dropoff_datetime") + F.make_interval(F.col("copy_id").cast("int"))))
    else:
        df = df.withColumn("copy_id", F.lit(0).cast("long"))

    (df.withColumn("pickup_date", F.to_date("tpep_pickup_datetime"))
       .repartition("pickup_date")
       .write.mode("overwrite").partitionBy("pickup_date").parquet(a.dst))
    print(f"files={len(files)} copies={a.copies} -> {a.dst}")


if __name__ == "__main__":
    main()
