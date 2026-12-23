"""Ingest documents from S3 into the pgvector table.

Environment variables: BUCKET, DB_HOST, DB_PASSWORD
Optional: CHUNK_SIZE (default 1000), CHUNK_OVERLAP (default 150)
Usage: python ingest.py [--reset]
"""
import io, json, os, re, sys, unicodedata

CHUNK_SIZE = int(os.environ.get("CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.environ.get("CHUNK_OVERLAP", "150"))
BEDROCK_REGION = "eu-north-1"


def clean(text):
    """Normalize extracted text: expand ligatures (fi, fl), drop control characters
    and soft hyphens, and collapse runs of spaces."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\x00", "").replace("\u00ad", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk(text, size=None, overlap=None):
    """Yield overlapping chunks of `size` characters."""
    size = CHUNK_SIZE if size is None else size
    overlap = CHUNK_OVERLAP if overlap is None else overlap
    step = max(1, size - overlap)
    i = 0
    while i < len(text):
        yield text[i:i + size]
        i += step


def embed(bedrock, text):
    r = bedrock.invoke_model(
        modelId="amazon.titan-embed-text-v2:0",
        body=json.dumps({"inputText": text, "dimensions": 1024, "normalize": True}),
    )
    return json.loads(r["body"].read())["embedding"]


def read_doc(s3, bucket, key):
    from pypdf import PdfReader
    data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    if key.lower().endswith(".pdf"):
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
    return data.decode("utf-8", errors="ignore")


def main(argv):
    import boto3, psycopg2

    bucket = os.environ["BUCKET"]
    db = dict(
        host=os.environ["DB_HOST"], port=5432,
        dbname="postgres", user="postgres",
        password=os.environ["DB_PASSWORD"], sslmode="require",
    )
    s3 = boto3.client("s3")
    bedrock = boto3.client("bedrock-runtime", region_name=BEDROCK_REGION)

    conn = psycopg2.connect(**db)
    cur = conn.cursor()
    if "--reset" in argv:
        cur.execute("TRUNCATE chunks RESTART IDENTITY")
        conn.commit()
        print("chunks table cleared")

    print("chunk size %d, overlap %d" % (CHUNK_SIZE, CHUNK_OVERLAP))
    for obj in s3.list_objects_v2(Bucket=bucket).get("Contents", []):
        key = obj["Key"]
        n = 0
        for c in chunk(clean(read_doc(s3, bucket, key))):
            if c.strip():
                cur.execute(
                    "INSERT INTO chunks (doc, content, embedding) VALUES (%s, %s, %s)",
                    (key, c, str(embed(bedrock, c))),
                )
                n += 1
        conn.commit()
        print("done", key, "-", n, "chunks")


if __name__ == "__main__":
    main(sys.argv[1:])
