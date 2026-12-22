import json, os, boto3, psycopg2

REGION = "eu-north-1"
MODEL_ID = os.environ["MODEL_ID"]
DB = dict(
    host="rag-db.cnlvjis0oq17.eu-north-1.rds.amazonaws.com", port=5432,
    dbname="postgres", user="postgres",
    password=os.environ["DB_PASSWORD"], sslmode="require",
)

bedrock = boto3.client("bedrock-runtime", region_name=REGION)
conn = psycopg2.connect(**DB)
cur = conn.cursor()

def embed(text):
    r = bedrock.invoke_model(
        modelId="amazon.titan-embed-text-v2:0",
        body=json.dumps({"inputText": text, "dimensions": 1024, "normalize": True}),
    )
    return json.loads(r["body"].read())["embedding"]

def ask(question):
    cur.execute(
        "SELECT doc, content FROM chunks ORDER BY embedding <=> %s::vector LIMIT 5",
        (str(embed(question)),),
    )
    rows = cur.fetchall()
    context = "\n\n".join(c for _, c in rows)
    resp = bedrock.converse(
        modelId=MODEL_ID,
        system=[{"text": "Answer only using the context provided. If the answer is not in the context, say you do not know."}],
        messages=[{"role": "user", "content": [{"text": "Context:\n" + context + "\n\nQuestion: " + question}]}],
        inferenceConfig={"maxTokens": 500, "temperature": 0},
    )
    answer = resp["output"]["message"]["content"][0]["text"]
    return answer, sorted(set(d for d, _ in rows))

while True:
    q = input("\nAsk (blank to quit): ").strip()
    if not q:
        break
    a, sources = ask(q)
    print("\n" + a + "\n\nSources: " + ", ".join(sources))