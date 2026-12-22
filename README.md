# RAG Chatbot on AWS

A chatbot that answers questions over your own documents, built on managed AWS services with cost guardrails. Answers are grounded in retrieved context and returned with source documents.

## Architecture

```mermaid
flowchart LR
    U["Browser chat UI"] -->|"POST with x-api-key"| L["AWS Lambda Function URL"]
    L -->|"embed question"| B1["Bedrock Titan Embeddings V2"]
    L -->|"vector search top 5"| D[("RDS PostgreSQL with pgvector")]
    L -->|"question and context"| B2["Bedrock Nova Lite"]
    B2 -->|"answer"| L
    S[("S3 documents")] -->|"ingest.py chunk and embed"| D
```

**Ingestion (offline):** `ingest.py` reads PDFs and text files from S3, splits them into overlapping chunks (2,000 characters, 200 overlap), embeds each chunk with Titan Text Embeddings V2 (1,024 dimensions) and stores text plus vector in PostgreSQL.

**Query (online):** the Lambda function embeds the question, retrieves the 5 nearest chunks with pgvector cosine distance, sends them to the model with an instruction to answer only from that context, and returns the answer with its source files.

## Stack

| Layer | Service |
|---|---|
| Document storage | Amazon S3 |
| Vector database | Amazon RDS for PostgreSQL + pgvector |
| Embeddings | Amazon Bedrock, Titan Text Embeddings V2 |
| Answer model | Amazon Bedrock, Nova Lite (any Bedrock chat model works via `MODEL_ID`) |
| API | AWS Lambda (Python 3.12) with a Function URL |
| Guardrails | AWS Budgets alerts + least-privilege IAM role + API key + input and output limits |
| Frontend | Single-file HTML page (`index.html`) |

## Repository layout

```
ingest.py            # S3 -> chunks -> embeddings -> pgvector
lambda_function.py   # query API (deployed to Lambda)
index.html           # chat UI
```

## Setup

1. **Budget first.** Create a monthly cost budget (for example USD 10) with email alerts in AWS Budgets.
2. **IAM.** Create a Lambda execution role with S3 read-only, Bedrock invoke and basic Lambda logging permissions.
3. **S3.** Create a private bucket (public access blocked) and upload your documents.
4. **Database.** Create an RDS PostgreSQL `db.t4g.micro` instance, then run:

   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   CREATE TABLE chunks (
     id SERIAL PRIMARY KEY,
     doc TEXT,
     content TEXT,
     embedding VECTOR(1024)
   );
   ```
5. **Ingest.**

   ```
   pip install boto3 psycopg2-binary pypdf
   set BUCKET, DB_HOST and DB_PASSWORD environment variables
   python ingest.py
   ```
6. **Deploy the API.** Build a zip containing `lambda_function.py` and a Linux build of `psycopg2`:

   ```
   pip install --platform manylinux2014_x86_64 --target package --implementation cp --python-version 3.12 --only-binary=:all: psycopg2-binary
   ```

   Upload it to a Python 3.12 / x86_64 Lambda function, set 512 MB memory and a 30 second timeout, add the environment variables `DB_HOST`, `DB_PASSWORD`, `MODEL_ID` and `API_KEY`, and create a Function URL with CORS allowing `content-type` and `x-api-key`.
7. **Open `index.html`**, enter the API key and ask a question.

## Cost guardrails

- **Budget alerts** notify before spend grows.
- **Least-privilege IAM:** the Lambda role can only read S3, invoke Bedrock and write logs.
- **API key** required on every request (`x-api-key` header).
- **Input limit:** questions are capped at 300 characters.
- **Output limit:** the model response is capped at 500 tokens.
- **Small, cheap model** for answers and a small embedding model for retrieval.
- **No NAT Gateway:** Lambda runs outside the VPC so there is no hourly NAT charge.
- **Stop the database** when not in use. RDS is the only component that bills by the hour.

## Approximate cost

Figures are estimates for light demo use; check current AWS pricing before relying on them.

| Component | Demo-scale cost |
|---|---|
| RDS `db.t4g.micro`, 20 GB | The main cost; roughly USD 12 to 15 per month if left running 24/7, covered by credits on the AWS Free plan |
| Bedrock embeddings (one-time ingest) | Cents for a few hundred pages |
| Bedrock answers (Nova Lite) | A fraction of a cent per question |
| Lambda, S3, logs | Effectively zero at demo traffic |

## What I would change for production

- **Private networking.** Put the database in private subnets and the Lambda in the VPC, with VPC endpoints for Bedrock and S3, instead of a publicly reachable database with SSL and a strong password.
- **Secrets Manager** for database credentials instead of Lambda environment variables, with rotation.
- **Real authentication.** Replace the shared API key with IAM auth, Amazon Cognito or API Gateway with usage plans and throttling.
- **Better retrieval.** Add an HNSW index on the `embedding` column, hybrid keyword plus vector search, reranking, and chunking that follows document structure (headings, pages).
- **Evaluation.** Build a small question-and-answer test set and track answer quality and retrieval hit rate over time.
- **Bedrock Guardrails** for content filtering and PII redaction.
- **Observability.** Structured logging, CloudWatch alarms on errors and latency, and per-request token usage tracking.
- **Infrastructure as code** (CDK or Terraform) and a CI pipeline for deployment.

## Notes

- Never commit credentials. Add `package/`, `function.zip` and any `.env` file to `.gitignore`.
- Use only documents you are allowed to index; avoid personal or confidential files in a public demo.
