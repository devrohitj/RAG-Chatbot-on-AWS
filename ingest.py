import io, json, os, re, sys, unicodedata
import boto3, psycopg2
from pypdf import PdfReader

BUCKET = os.environ["BUCKET"]
BEDROCK_REGION = "eu-north-1"
CHUNK_SIZE = int(os.environ.get("CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.environ.get("CHUNK_OVERLAP", "150"))
DB = dict(
    host=os.environ["DB_HOST"], port=5432,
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


def clean(text):
    """Normalize extracted text: expand ligatures (fi, fl), drop control characters
    and soft hyphens, and collapse runs of spaces."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\x00", "").replace("\u00ad", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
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
if "--reset" in sys.argv:
    cur.execute("TRUNCATE chunks RESTART IDENTITY")
    conn.commit()
    print("chunks table cleared")

print("chunk size %d, overlap %d" % (CHUNK_SIZE, CHUNK_OVERLAP))
for obj in s3.list_objects_v2(Bucket=BUCKET).get("Contents", []):
    key = obj["Key"]
    n = 0
    for c in chunk(clean(read_doc(key))):
        if c.strip():
            cur.execute(
                "INSERT INTO chunks (doc, content, embedding) VALUES (%s, %s, %s)",
                (key, c, str(embed(c))),
            )
            n += 1
    conn.commit()
    print("done", key, "-", n, "chunks")
