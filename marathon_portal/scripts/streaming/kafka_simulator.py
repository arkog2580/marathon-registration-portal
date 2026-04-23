"""
scripts/streaming/kafka_simulator.py
--------------------------------------
Simulates real-time marathon registration events using Kafka.
Requires: kafka-python, a running Kafka broker (or Docker compose below).

Producer: streams synthetic registration events to topic `marathon-registrations`
Consumer: reads events, validates, and prints a live feed

Quick start (Docker):
    docker run -d --name kafka -p 9092:9092 \\
        -e KAFKA_ADVERTISED_LISTENERS=PLAINTEXT://localhost:9092 \\
        -e KAFKA_LISTENERS=PLAINTEXT://0.0.0.0:9092 \\
        -e KAFKA_ZOOKEEPER_CONNECT=zookeeper:2181 \\
        confluentinc/cp-kafka:latest

Usage:
    python scripts/streaming/kafka_simulator.py producer   # stream events
    python scripts/streaming/kafka_simulator.py consumer   # consume events
"""

import json
import random
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

# Optional import – kafka-python is a bonus feature
try:
    from kafka import KafkaProducer, KafkaConsumer
    KAFKA_AVAILABLE = True
except ImportError:
    KAFKA_AVAILABLE = False

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from config.logger import get_logger

logger = get_logger(__name__)

TOPIC          = "marathon-registrations"
BOOTSTRAP      = "localhost:9092"
EVENTS         = ["EVT001", "EVT002", "EVT003", "EVT004", "EVT005"]
CITIES         = ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Kolkata", "Pune"]
CATEGORIES     = ["Open", "Elite", "Veteran (40+)", "Junior (U18)"]
PAYMENT_STATUS = ["Paid", "Paid", "Paid", "Pending"]


def _make_event() -> dict:
    """Generate a single synthetic registration event."""
    return {
        "event_type":      "REGISTRATION",
        "timestamp":       datetime.utcnow().isoformat(),
        "registration_id": f"LIVE_{uuid.uuid4().hex[:10].upper()}",
        "participant_id":  f"P{uuid.uuid4().int % 100000:08d}",
        "event_id":        random.choice(EVENTS),
        "first_name":      random.choice(["Arjun","Priya","Rohit","Sneha","Karan","Anita","Dev","Meera"]),
        "last_name":       random.choice(["Sharma","Patel","Singh","Kumar","Iyer","Nair","Das","Roy"]),
        "city":            random.choice(CITIES),
        "age":             random.randint(18, 60),
        "gender":          random.choice(["Male", "Female"]),
        "category":        random.choice(CATEGORIES),
        "amount_paid":     round(random.uniform(500, 3000), 2),
        "payment_status":  random.choice(PAYMENT_STATUS),
    }


# ─────────────────────────────────────────────────────────────
# Producer
# ─────────────────────────────────────────────────────────────

def run_producer(events_per_second: float = 2.0, max_events: int = 100):
    """Stream synthetic registration events to Kafka."""
    if not KAFKA_AVAILABLE:
        logger.warning("kafka-python not installed → running in SIMULATION mode (console only)")
        _simulate_producer(events_per_second, max_events)
        return

    producer = KafkaProducer(
        bootstrap_servers = BOOTSTRAP,
        value_serializer  = lambda v: json.dumps(v).encode("utf-8"),
        acks              = "all",
        retries           = 3,
    )
    logger.info("🚀 Kafka producer started → topic: %s", TOPIC)

    sent = 0
    try:
        while sent < max_events:
            event = _make_event()
            producer.send(TOPIC, value=event, key=event["registration_id"].encode())
            logger.info("  → Sent [%d/%d] %s", sent+1, max_events, event["registration_id"])
            sent += 1
            time.sleep(1.0 / events_per_second)
    finally:
        producer.flush()
        producer.close()
        logger.info("Producer closed. Sent %d events.", sent)


def _simulate_producer(eps: float, max_events: int):
    """Console-only simulation when Kafka is unavailable."""
    print(f"\n🎮 KAFKA SIMULATION MODE (no broker required)")
    print(f"   Topic: {TOPIC} | Rate: {eps} evt/s | Total: {max_events}\n")
    for i in range(max_events):
        evt = _make_event()
        print(f"  [{i+1:03d}] {evt['timestamp']} | {evt['registration_id']} | "
              f"{evt['first_name']} {evt['last_name']} | {evt['city']} | {evt['payment_status']}")
        time.sleep(1.0 / eps)
    print("\n✅ Simulation complete.\n")


# ─────────────────────────────────────────────────────────────
# Consumer
# ─────────────────────────────────────────────────────────────

def run_consumer(timeout_ms: int = 30_000):
    """Consume and validate registration events from Kafka."""
    if not KAFKA_AVAILABLE:
        logger.warning("kafka-python not installed → consumer not available")
        return

    consumer = KafkaConsumer(
        TOPIC,
        bootstrap_servers    = BOOTSTRAP,
        auto_offset_reset    = "earliest",
        enable_auto_commit   = True,
        group_id             = "marathon-validator",
        value_deserializer   = lambda m: json.loads(m.decode("utf-8")),
        consumer_timeout_ms  = timeout_ms,
    )
    logger.info("👂 Kafka consumer started → topic: %s", TOPIC)

    count = 0
    for msg in consumer:
        evt = msg.value
        valid = (
            evt.get("age", 0) in range(10, 101)
            and evt.get("payment_status") in {"Paid", "Pending", "Refunded"}
            and evt.get("event_id", "") in set(EVENTS)
        )
        flag  = "✔ VALID" if valid else "⚠ INVALID"
        logger.info("  ← [%s] %s | %s %s | %s",
                    flag, evt.get("registration_id"),
                    evt.get("first_name"), evt.get("last_name"),
                    evt.get("city"))
        count += 1

    logger.info("Consumer finished. Processed %d messages.", count)
    consumer.close()


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "producer"
    if mode == "producer":
        run_producer(events_per_second=2, max_events=50)
    elif mode == "consumer":
        run_consumer()
    else:
        print("Usage: kafka_simulator.py [producer|consumer]")
