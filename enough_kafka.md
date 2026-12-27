# Kafka command line cheatsheet

## Connect

```bash
# start Kafka (from the repo root)
docker compose -f setup-kafka/docker-compose.yml up -d kafka

# enter the container
docker exec -it sparkstreaming-kafka bash

# inside: save the address once to type less, all the commands below use $B
B="--bootstrap-server localhost:9094"
```

`exit` = leave the container, Ctrl+C = stop a command

Without entering the container, write the address in full:

```bash
docker exec -it sparkstreaming-kafka kafka-console-consumer --bootstrap-server localhost:9094 --topic cars --from-beginning
```

There is no database to choose and no shell like psql: you give the topic in each command.

## I want to...

| I want to... | Command |
|---|---|
| see my topics | `kafka-topics $B --list` |
| check that Spark wrote something | `kafka-get-offsets $B --topic cars` before and after: the number must go up |
| see the messages | `kafka-console-consumer $B --topic cars --from-beginning --max-messages 5` |
| watch the messages arrive live | `kafka-console-consumer $B --topic cars` |
| send a test message | `kafka-console-producer $B --topic cars` |
| empty a topic | delete it and create it again, see "Start again from zero" |

## The minimum to understand

```
broker (the Kafka server, localhost:9094)
  └── topic "cars"
        ├── partition 0:  [0] [1] [2] [3] [4] ...  <- new messages go at the end
        ├── partition 1:  [0] [1] [2] ...
        └── partition 2:  [0] [1] [2] [3] ...
                           ^ offset
```

| Word | Meaning | Like |
|---|---|---|
| broker | a Kafka server, several brokers = a cluster | a database server |
| topic | a named list of messages | a table |
| message | a value, with an optional key | a row |
| partition | a topic is cut into partitions, to read and write in parallel | a file of the table |
| offset | the number of a message inside its partition: 0, 1, 2... | a line number |
| key | chooses the partition: same key = same partition (until you add partitions) | not a primary key: duplicates are allowed |
| producer | writes messages | `INSERT` |
| consumer | reads messages | `SELECT` |
| consumer group | consumers that share the partitions between them | a team |
| lag | messages written but not read yet by a group | |
| replication factor | number of copies of each partition, on different brokers | a spare copy if a broker fails, not a backup: a delete is copied too |

The rules to remember:

1. You can only add at the end: no update, no overwrite
2. Reading does not delete: each consumer group has its own position (offset), like a bookmark
3. The order is kept inside one partition, not across the whole topic
4. Each partition has its own offsets: a message is found by topic + partition + offset
5. In one group, a partition is read by only one consumer: 3 partitions = 3 active consumers at most
6. By default, messages are deleted after about 7 days or a bit later, read or not

## Topics

| Command | SQL equivalent | What it does |
|---|---|---|
| `kafka-topics $B --list` | `SHOW TABLES` | list the topics |
| `kafka-topics $B --describe --topic cars` | `DESCRIBE cars` | partitions, replicas, config |
| `kafka-topics $B --create --topic cars --partitions 1 --replication-factor 1` | `CREATE TABLE` | create a topic |
| `kafka-topics $B --alter --topic cars --partitions 3` | | add partitions (can never go down), a key may then go to another partition |
| `kafka-topics $B --delete --topic cars` | `DROP TABLE` | delete the topic and its messages, no undo |
| `kafka-get-offsets $B --topic cars` | `SELECT count(*)` | next offset of each partition |

`kafka-get-offsets` prints `topic:partition:offset`. `cars:0:406` = 406 messages were written
to partition 0 (this is the count only if no old message was removed).

## Write messages

One line = one message, Ctrl+C to stop

```bash
# value only
kafka-console-producer $B --topic cars

# key and value, typed as  key:value
kafka-console-producer $B --topic cars --property parse.key=true --property key.separator=:
```

## Read messages

```bash
# only the new messages
kafka-console-consumer $B --topic cars

# all the messages
kafka-console-consumer $B --topic cars --from-beginning

# the first 5, then stop
kafka-console-consumer $B --topic cars --from-beginning --max-messages 5

# with key, partition, offset and timestamp
kafka-console-consumer $B --topic cars --from-beginning \
  --property print.key=true --property print.partition=true \
  --property print.offset=true --property print.timestamp=true

# from a given offset of a partition
kafka-console-consumer $B --topic cars --partition 0 --offset 100
```

Reading does not remove the messages.

## With Spark

| Option | Side | What it does |
|---|---|---|
| `kafka.bootstrap.servers` | both | address of Kafka |
| `subscribe` | read | topic(s) to read: `"cars,bikes"` |
| `startingOffsets` | read | `earliest` = all, `latest` = only new (default for a stream), used only without a checkpoint |
| `maxOffsetsPerTrigger` | read | about how many messages per batch |
| `topic` | write | topic to write to |
| `checkpointLocation` | the query (`writeStream`) | remembers what was already read, required to write to Kafka |

- Kafka gives `key` and `value` as bytes: `cast(value as string)`
- to write, a `value` column is required, `key` is optional
- Spark writes to Kafka at-least-once: duplicates are possible after a crash

## Common problems

| What you see | Why | What to do |
|---|---|---|
| `Connection to node -1 ... could not be established` | wrong port, or Kafka is stopped | use 9094 (not 9092), check with `docker ps` |
| Spark writes nothing, no error | often: the checkpoint says the files were already sent | see "Start again from zero" |
| Spark reads nothing, no error | `startingOffsets` is `latest` by default: only new messages | `earliest`, or send a new message |
| a topic you never created | typo: here Kafka creates a missing topic by itself | `--list`, then delete the wrong one |
| `key` and `value` are unreadable in Spark | they arrive as bytes | `cast(value as string)` |
| `Failed to find data source: kafka` | the Spark connector is missing | `spark.jars.packages`, see `05_kafka_and_structured_streaming.py` |

## Start again from zero

Spark writes nothing and shows no error? Often, the checkpoint says the files were already sent.
Stop the Spark job, then reset the topic **and** the checkpoint (from the repo root):

```bash
docker exec sparkstreaming-kafka kafka-topics --bootstrap-server localhost:9094 --delete --topic cars
docker exec sparkstreaming-kafka kafka-topics --bootstrap-server localhost:9094 --create --topic cars --partitions 1 --replication-factor 1
rm -r checkpoints/write_to_kafka   # the folder of the function you run
```

---

# Less often

## Consumer groups

| Command | What it does |
|---|---|
| `kafka-consumer-groups $B --list` | list the groups |
| `kafka-consumer-groups $B --describe --group my_group` | position and LAG (messages not read yet) |
| `kafka-consumer-groups $B --group my_group --topic cars --reset-offsets --to-earliest --execute` | read again from the start (stop the consumers first) |

Spark does not use this to remember its position: it uses its own checkpoint.

## How long messages are kept

Default: 7 days, then Kafka can delete them, read or not (it deletes old files of messages, so it can be later)

```bash
# show the config of the topic
kafka-configs $B --describe --topic cars

# keep the messages 1 day (in milliseconds)
kafka-configs $B --alter --topic cars --add-config retention.ms=86400000

# back to the default
kafka-configs $B --alter --topic cars --delete-config retention.ms
```

## Practice: see it with your own eyes (5 minutes)

Inside the container, with a separate topic `demo`

```bash
B="--bootstrap-server localhost:9094"

# 1. a topic with 3 partitions
kafka-topics $B --create --topic demo --partitions 3 --replication-factor 1

# 2. send 6 messages, as key:value
printf 'ford:torino\nbmw:2002\nford:mustang\naudi:100\nbmw:320i\nford:pinto\n' | \
  kafka-console-producer $B --topic demo --property parse.key=true --property key.separator=:

# 3. where did they go?
kafka-console-consumer $B --topic demo --from-beginning --max-messages 6 \
  --property print.key=true --property print.partition=true --property print.offset=true
```

```
Partition:0  Offset:0  ford  torino
Partition:0  Offset:1  bmw   2002
Partition:0  Offset:2  ford  mustang
Partition:0  Offset:3  bmw   320i
Partition:0  Offset:4  ford  pinto
Partition:1  Offset:0  audi  100
```

- all the `ford` are in the same partition, in the order they were sent: same key = same partition
- `ford` and `bmw` share partition 0: a partition can hold several keys
- partition 2 is empty: with few keys, the partitions are not balanced
- the offsets start at 0 again in partition 1

```bash
# 4. read as a group, twice (stops after 6 seconds without messages, the TimeoutException is normal)
kafka-console-consumer $B --topic demo --from-beginning --group team --timeout-ms 6000
kafka-console-consumer $B --topic demo --from-beginning --group team --timeout-ms 6000
```

First time: 6 messages. Second time: 0, because Kafka remembers that `team` already read them.
Same idea as the Spark checkpoint. The messages are still there for the other readers.

```bash
# 5. send one more message, then look at the LAG column: 1 = one message not read yet by team
echo 'ford:fiesta' | kafka-console-producer $B --topic demo --property parse.key=true --property key.separator=:
kafka-consumer-groups $B --describe --group team

# 6. clean up
kafka-consumer-groups $B --delete --group team
kafka-topics $B --delete --topic demo
```
