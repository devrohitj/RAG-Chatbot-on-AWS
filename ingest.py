import io, json, os, boto3, psycopg2
from pypdf import PdfReader

BUCKET = "rohit-rag-docs"
BEDROCK_REGION = "eu-north-1"
DB = dict(
    host="rag-db.cnlvjis0oq17.eu-north-1.rds.amazonaws.com", port=5432,
    dbname="postgres", user="postgres",
    password=os.environ["DB_PASSWORD"], sslmode="require",
)

s3 = boto3.client("s3")
bedrock = boto3.client("bedrock-runtime", region_name=BEDROCK_REGION)

def embed(text):
    r = bedrock.invoke_model(
        modelId="amazon.titan-embed-text-v2:0",
        body=json.dumps({"inputText": text, "dimensions": 1024, "normalize": True}),
    )
    return json.loads(r["body"].read())["embedding"]

def chunk(text, size=2000, overlap=200):
    i = 0
    while i < len(text):
        yield text[i:i + size]
        i += size - overlap

def read_doc(key):
    data = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
    if key.lower().endswith(".pdf"):
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
    return data.decode("utf-8", errors="ignore")

conn = psycopg2.connect(**DB)
cur = conn.cursor()
for obj in s3.list_objects_v2(Bucket=BUCKET).get("Contents", []):
    key = obj["Key"]
    for c in chunk(read_doc(key)):
        if c.strip():
            cur.execute(
                "INSERT INTO chunks (doc, content, embedding) VALUES (%s, %s, %s)",
                (key, c, str(embed(c))),
            )
    conn.commit()
    print("done", key)