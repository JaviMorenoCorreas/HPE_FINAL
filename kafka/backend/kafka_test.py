from kafka import KafkaConsumer
import json
import uuid

print("Creando consumer...", flush=True)

consumer = KafkaConsumer(
    "aruba.events",
    "aruba.weather",
    bootstrap_servers=["10.10.48.30:9092"],
    group_id=f"debug-{uuid.uuid4()}",
    auto_offset_reset="earliest",
    enable_auto_commit=False,

    security_protocol="SASL_PLAINTEXT",
    sasl_mechanism="SCRAM-SHA-256",
    sasl_plain_username="cyberqueens",
    sasl_plain_password="2c5233ea9ba57233a407c5a3c1343ea3",

    request_timeout_ms=30000,
    session_timeout_ms=10000,
    consumer_timeout_ms=20000,

    value_deserializer=lambda m: json.loads(m.decode("utf-8")),
)

print("Consumer creado. Leyendo mensajes...", flush=True)

for message in consumer:
    print(f"[{message.topic}] offset={message.offset}", flush=True)
    print(message.value, flush=True)

print("Fin: no llegaron mensajes en 20s", flush=True)