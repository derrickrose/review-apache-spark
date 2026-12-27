# MongoDB command line (mongosh) cheatsheet

## Connect

```bash
# start MongoDB (from the repo root)
docker compose -f setup-kafka/docker-compose.yml up -d mongodb

# open mongosh in the rtjvm database
docker exec -it sparkstreaming-mongodb mongosh rtjvm

# run one command without entering mongosh
docker exec sparkstreaming-mongodb mongosh rtjvm --quiet --eval "db.cars.countDocuments()"
```

Or enter the container first, and choose the database later:

```bash
docker exec -it sparkstreaming-mongodb bash
mongosh          # no database given: opens "test"
```

```
show dbs         list the databases
use rtjvm        switch to rtjvm, the prompt becomes rtjvm>
db               check which database you are in
```

`exit` = leave mongosh, then `exit` again = leave the container

## The minimum to understand

| MongoDB | SQL | Meaning |
|---|---|---|
| database | database | |
| collection | table | a group of documents |
| document | row | a JSON-like object, can contain lists and other objects |
| field | column | two documents can have different fields |
| `_id` | primary key | unique, created automatically if you do not give it |

The rules to remember:

1. No `CREATE TABLE`: the database and the collection are created at the first insert
2. So a typo creates a new collection, or reads an empty one, without any error
3. By default, no fixed schema: MongoDB does not check the names or the types of the fields
4. Upper and lower case matter: `Name` and `name` are two different fields

## Explore

| mongosh | MySQL | What it does |
|---|---|---|
| `show dbs` | `SHOW DATABASES;` | list the databases (an empty one is not shown) |
| `use rtjvm` | `USE rtjvm;` | switch database |
| `show collections` | `SHOW TABLES;` | list the collections |
| `db.cars.findOne()` | `DESCRIBE cars;` (closest) | no fixed schema: look at one document |
| `db.cars.countDocuments()` | `SELECT count(*) FROM cars;` | count |
| `db.cars.getIndexes()` | `SHOW INDEX FROM cars;` | list the indexes |

Tab = complete a name, up arrow = previous command, `it` = next results, Ctrl+C = cancel

## Read

```js
db.cars.find().limit(5)

// WHERE Origin = 'USA'
db.cars.find({ Origin: "USA" })

// SELECT Name, Horsepower ... WHERE Origin = 'USA' (1 = show, 0 = hide)
db.cars.find({ Origin: "USA" }, { Name: 1, Horsepower: 1, _id: 0 })

// WHERE Horsepower > 200 AND Origin = 'USA' ORDER BY Horsepower DESC LIMIT 5
db.cars.find({ Horsepower: { $gt: 200 }, Origin: "USA" }).sort({ Horsepower: -1 }).limit(5)

// WHERE Origin = 'USA' OR Cylinders = 4
db.cars.find({ $or: [{ Origin: "USA" }, { Cylinders: 4 }] })

// WHERE Name LIKE '%ford%'
db.cars.find({ Name: /ford/ })

// SELECT Origin, count(*) ... GROUP BY Origin ORDER BY count(*) DESC
db.cars.aggregate([{ $group: { _id: "$Origin", total: { $sum: 1 } } }, { $sort: { total: -1 } }])
```

| Operator | SQL |
|---|---|
| `$gt` `$gte` `$lt` `$lte` | `>` `>=` `<` `<=` |
| `$ne` | `<>` (but also returns the documents without the field) |
| `$in: ["USA", "Japan"]` | `IN ('USA', 'Japan')` |
| `$exists: false` | the field is missing |

## Create and change

```js
db.cars_demo.insertOne({ _id: 1, name: "ford torino", horsepower: 140 })
db.cars_demo.insertMany([{ _id: 2, name: "bmw 2002" }, { _id: 3, name: "audi 100", tags: ["old", "red"] }])

// $set: changes only these fields
db.cars_demo.updateOne({ _id: 1 }, { $set: { horsepower: 150 } })
db.cars_demo.updateMany({}, { $set: { checked: true } })   // {} = ALL the documents

db.cars_demo.deleteOne({ _id: 2 })
```

## Upsert: insert, or update if it already exists

Running it twice gives the same result: this is how to avoid duplicates

```js
db.cars_demo.updateOne({ _id: 1 }, { $set: { name: "ford torino", horsepower: 160 } }, { upsert: true })
```

## Slow query

```js
db.cars_demo.createIndex({ name: 1 })
db.cars_demo.find({ name: "ford torino" }).explain("executionStats")
```

- `COLLSCAN` = reads the whole collection
- `IXSCAN` = uses an index

## Delete

No undo here: transactions need a replica set, and this container is a single server without one

```js
db.cars_demo.deleteMany({})   // {} = remove ALL the documents, keep the collection
db.cars_demo.drop()           // remove the collection
```

Before a `deleteMany`, run `find` with the same filter to see what will be deleted.

## With Spark

Connector: `org.mongodb.spark:mongo-spark-connector_2.12:10.4.0` (2.12 = Scala version of PySpark 3.5)

```python
(
    cars_df.writeStream.format("mongodb")
    .option("connection.uri", "mongodb://localhost:27017")
    .option("database", "rtjvm")
    .option("collection", "cars")
    .option("checkpointLocation", "checkpoints/mongodb")
    .outputMode("append")
    .start()
    .awaitTermination()
)
```

- the connector has a streaming sink: no need for `foreachBatch`, unlike JDBC
- nothing written, no error? The checkpoint may say the files were already sent: delete its folder
- a document without `_id` gets a new one: the same data written twice = duplicates
- to avoid it, give your own unique `_id` column: by default, the document with the same `_id` is replaced

## Common problems

| What you see | Why | What to do |
|---|---|---|
| `find()` shows nothing | wrong database, or typo in the collection or field name | `db`, `show collections`, `findOne()` |
| `ECONNREFUSED` | MongoDB is stopped, or wrong port | `docker ps`, port 27017 |
| `E11000 duplicate key error` | this `_id` already exists | use an upsert |

---

# Less often

## Files

In bash, inside the container (not in mongosh)

```bash
mongoexport --db rtjvm --collection cars --out /tmp/cars.json
mongoimport --db rtjvm --collection cars --file /tmp/cars.json
```
