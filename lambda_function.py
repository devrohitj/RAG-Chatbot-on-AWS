import json, os, boto3, psycopg2

bedrock = boto3.client("bedrock-runtime", region_name="eu-north-1")
MODEL_ID = os.environ["MODEL_ID"]
API_KEY = os.environ["API_KEY"]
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
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if headers.get("x-api-key") != API_KEY:
        return reply(401, {"error": "unauthorized"})
    try:
        question = json.loads(event.get("body") or "{}").get("question", "").strip()
    except Exception:
        return reply(400, {"error": "invalid json"})
    if not question or len(question) > 300:
        return reply(400, {"error": "question must be 1-300 characters"})
    try:
        cur = get_conn().cursor()
        cur.execute(
            "SELECT doc, content FROM chunks ORDER BY embedding <=> %s::vector LIMIT 5",
            (str(embed(question)),),
        )
        rows = cur.fetchall()
        context_text = "\n\n".join(c for _, c in rows)
        r = bedrock.converse(
            modelId=MODEL_ID,
            system=[{"text": "Answer only using the context provided. If the answer is not in the context, say you do not know."}],
            messages=[{"role": "user", "content": [{"text": "Context:\n" + context_text + "\n\nQuestion: " + question}]}],
            inferenceConfig={"maxTokens": 500, "temperature": 0},
        )
        answer = r["output"]["message"]["content"][0]["text"]
        return reply(200, {"answer": answer, "sources": sorted(set(d for d, _ in rows))})
    except Exception as e:
        conn = None
        print("error:", repr(e))
        return reply(500, {"error": "server error"})