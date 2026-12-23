import json, os, time, boto3, psycopg2

bedrock = boto3.client("bedrock-runtime", region_name="eu-north-1")
MODEL_ID = os.environ["MODEL_ID"]
API_KEY = os.environ["API_KEY"]
DEFAULT_TOP_K = int(os.environ.get("TOP_K", "5"))
MAX_TOP_K = 10
conn = None


def get_conn():
    global conn
    if conn is None or conn.closed:
        conn = psycopg2.connect(
            host=os.environ["DB_HOST"], port=5432, dbname="postgres",
            user="postgres", password=os.environ["DB_PASSWORD"],
            sslmode="require", connect_timeout=5,
        )
        conn.autocommit = True
    return conn


def embed(text):
    r = bedrock.invoke_model(
        modelId="amazon.titan-embed-text-v2:0",
        body=json.dumps({"inputText": text, "dimensions": 1024, "normalize": True}),
    )
    return json.loads(r["body"].read())["embedding"]


def reply(code, body):
    return {"statusCode": code, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def lambda_handler(event, context):
    global conn
    started = time.time()
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if headers.get("x-api-key") != API_KEY:
        return reply(401, {"error": "unauthorized"})
    try:
        payload = json.loads(event.get("body") or "{}")
    except Exception:
        return reply(400, {"error": "invalid json"})

    question = str(payload.get("question", "")).strip()
    if not question or len(question) > 300:
        return reply(400, {"error": "question must be 1-300 characters"})
    try:
        top_k = max(1, min(MAX_TOP_K, int(payload.get("top_k", DEFAULT_TOP_K))))
    except (TypeError, ValueError):
        return reply(400, {"error": "top_k must be a number"})

    try:
        vec = str(embed(question))
        cur = get_conn().cursor()
        cur.execute(
            "SELECT id, doc, content, embedding <=> %s::vector AS dist "
            "FROM chunks ORDER BY dist LIMIT %s",
            (vec, top_k),
        )
        rows = cur.fetchall()
        passages = [
            {"chunk_id": r[0], "doc": r[1], "text": r[2], "distance": round(float(r[3]), 4)}
            for r in rows
        ]
        context_text = "\n\n".join(p["text"] for p in passages)

        r = bedrock.converse(
            modelId=MODEL_ID,
            system=[{"text": "Answer only using the context provided. If the answer is not in the context, say you do not know."}],
            messages=[{"role": "user", "content": [{"text": "Context:\n" + context_text + "\n\nQuestion: " + question}]}],
            inferenceConfig={"maxTokens": 500, "temperature": 0},
        )
        answer = r["output"]["message"]["content"][0]["text"]
        usage = r.get("usage", {})
        latency_ms = int((time.time() - started) * 1000)

        # one structured log line per request (visible in CloudWatch Logs)
        print(json.dumps({
            "event": "query", "top_k": top_k, "latency_ms": latency_ms,
            "input_tokens": usage.get("inputTokens"), "output_tokens": usage.get("outputTokens"),
            "question_chars": len(question),
        }))

        return reply(200, {
            "answer": answer,
            "sources": sorted(set(p["doc"] for p in passages)),
            "passages": passages,
            "usage": {"input_tokens": usage.get("inputTokens"), "output_tokens": usage.get("outputTokens")},
            "latency_ms": latency_ms,
            "top_k": top_k,
        })
    except Exception as e:
        conn = None
        print("error:", repr(e))
        return reply(500, {"error": "server error"})
