# RAG Chatbot on AWS

Helps a team find answers in long policy and compliance documents without reading hundreds of pages. Every answer shows the passages it came from, so users can verify it.

**Live demo:** https://devrohitj.github.io/RAG-Chatbot-on-AWS/ (API key required)

![Chat answering a question with its retrieved passages](chat-passages.png)

A chatbot that answers questions over your own documents, built on managed AWS services with security and cost guardrails. Each answer is grounded in retrieved passages, which the UI shows alongside the answer.

The demo indexes the public AWS Well-Architected **Digital Sovereignty Lens** (about 215 pages, 529 chunks).

## Architecture

```mermaid
flowchart LR
    U["Browser chat UI"] -->|"POST with x-api-key"| L["AWS Lambda Function URL"]
    L -->|"embed question"| B1["Bedrock Titan Embeddings V2"]
    L -->|"vector search top 8"| D[("RDS PostgreSQL with pgvector")]
    L -->|"question and context"| B2["Bedrock Nova Lite"]
    B2 -->|"answer"| L
    S[("S3 documents")] -->|"ingest.py clean chunk and embed"| D
```

**Ingestion (offline):** `ingest.py` reads PDFs and text files from S3, extracts text and cleans it (Unicode normalization expands ligatures such as "ﬁ", control characters and extra whitespace are removed), splits it into overlapping chunks (1,000 characters, 150 overlap), embeds each chunk with Titan Text Embeddings V2 (1,024 dimensions) and stores the text and vector in PostgreSQL.

**Query (online):** the Lambda function embeds the question, retrieves the 8 nearest chunks by cosine distance with pgvector (`TOP_K`, 1 to 10), sends them to the model with an instruction to answer only from that context, and returns the answer, the retrieved passages, token usage and latency.

## Stack

| Layer | Service |
|---|---|
| Document storage | Amazon S3 |
| Vector database | Amazon RDS for PostgreSQL + pgvector |
| Embeddings | Amazon Bedrock, Titan Text Embeddings V2 |
| Answer model | Amazon Bedrock, Nova Lite (any Bedrock chat model works via `MODEL_ID`) |
| API | AWS Lambda (Python 3.12) with a Function URL |
| Guardrails | AWS Budgets, least-privilege IAM, API key, input and output limits |
| Frontend | Single-file HTML page on GitHub Pages |

## Repository layout

```
ingest.py              S3 -> clean -> chunk -> embeddings -> pgvector
lambda_function.py     query API (deployed to Lambda)
index.html             chat UI with retrieved passages
eval.py                runs a question set against the API
eval_questions.json    19 evaluation questions (16 answerable, 3 not)
evaluation/            saved results from each configuration tested
```

## Setup

1. **Budget first.** Create a monthly cost budget (for example USD 10) with email alerts in AWS Budgets.
2. **IAM.** Create a Lambda execution role (see the IAM section below).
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
5. **Ingest.** Install dependencies, set `BUCKET`, `DB_HOST` and `DB_PASSWORD` as environment variables and run the script. `--reset` clears the table first:

   ```
   pip install boto3 psycopg2-binary pypdf
   python ingest.py --reset
   ```
6. **Deploy the API.** Package `lambda_function.py` with a Linux build of `psycopg2`:

   ```
   pip install --platform manylinux2014_x86_64 --target package --implementation cp --python-version 3.12 --only-binary=:all: psycopg2-binary
   ```

   Zip the contents, upload to a Python 3.12 / x86_64 Lambda function with 512 MB memory and a 30 second timeout, set the environment variables `DB_HOST`, `DB_PASSWORD`, `MODEL_ID`, `API_KEY` and optionally `TOP_K`, and create a Function URL with CORS limited to your site's origin and the headers `content-type` and `x-api-key`.
7. **Open `index.html`**, enter the API key and ask a question.
8. Tests: pytest (28 unit tests, run on every push with GitHub Actions)![tests](https://github.com/devrohitj/RAG-Chatbot-on-AWS/actions/workflows/tests.yml/badge.svg)

## Security and IAM

- **Execution role:** the Lambda function runs with its own role. It currently uses AWS managed policies (S3 read-only, Bedrock access and basic Lambda logging) for speed of setup.
- **Tighter in production:** the query path never reads S3, so that policy can be removed, and Bedrock access should be narrowed to `bedrock:InvokeModel` and `bedrock:Converse` on the exact model and inference profile ARNs in use.
- **Authentication:** every request needs an `x-api-key` header. The key is stored as a Lambda environment variable and compared on each request. The Function URL itself has auth type NONE, so the key is the only gate. See the production section for stronger options.
- **CORS:** the Function URL only allows browser calls from the GitHub Pages origin.
- **Input validation:** questions must be 1 to 300 characters, `top_k` is clamped to 1 to 10 and the request body must be valid JSON.
- **Output limit:** the model response is capped at 500 tokens.
- **Database access:** the database requires SSL and a strong master password. Because Lambda runs outside a VPC it connects over the public endpoint, so the security group allows port 5432 from the internet. This is a deliberate demo trade-off to avoid VPC endpoints and NAT Gateway costs, and it is the main thing I would change for production.
- **Ingestion credentials:** ingestion runs from a laptop with an IAM access key. Use short-lived credentials (for example IAM Identity Center) and delete the key when finished.

## Privacy

- The demo indexes a public AWS document. No personal or confidential files are in the repository or the database.
- Storage and the database are in `eu-north-1` (Stockholm). Model calls use EU inference profiles (`eu.` prefix), so inference stays in EU regions. Check Bedrock's data protection documentation for how prompts are handled before indexing sensitive material.
- The application does not store questions or answers. CloudWatch logs contain only metadata per request: latency, `top_k`, question length and token counts. Error lines log the exception text.
- API key holders can read the full text of retrieved passages, so only index content they are allowed to see.

## Latency and token usage

Measured on the live API during evaluation (19 requests per run, Nova Lite):

| Metric | Value |
|---|---|
| Median latency | about 1.0 to 1.1 s across runs |
| Slowest request | 1.5 to 2.3 s |
| Typical request (top-k 8, 1,000-character chunks) | about 1,500 input tokens, about 56 output tokens |

Most input tokens come from the retrieved chunks, so `top_k` and chunk size set the cost per question (see the evaluation below). Each response includes a `usage` object and `latency_ms`, and the Lambda writes one structured log line per request.

## Cost controls and approximate cost

- Budget alerts notify before spend grows.
- Small, low-cost models are used for embeddings and answers.
- Lambda runs outside the VPC, so there is no NAT Gateway charge.
- Questions are length-capped and responses are token-capped.
- RDS is the only component that bills by the hour. Stop the instance when not in use (AWS restarts a stopped instance after 7 days).

Estimates for light demo use; check current AWS pricing:

| Component | Demo-scale cost |
|---|---|
| RDS `db.t4g.micro`, 20 GB | The main cost, roughly USD 12 to 15 per month if left running 24/7, covered by credits on the AWS Free plan |
| Bedrock embeddings (one-time ingest) | Cents for a few hundred pages |
| Bedrock answers (Nova Lite) | A fraction of a cent per question at about 1,500 input tokens |
| Lambda, S3, logs | Effectively zero at demo traffic |

## Evaluation

I wrote 19 questions from the indexed document: 16 answerable (lists, definitions, tool names, best-practice lookups) and 3 the document cannot answer. `eval.py` calls the live API and records three things per question:

- **Passage retrieved:** a phrase I chose from the source passage appears in the retrieved chunks, and at which rank.
- **Answer keywords:** at least half of the expected keywords appear in the answer.
- **Refusal:** for unanswerable questions, the bot says it does not know.

A failure is labelled a retrieval miss (the passage was not retrieved) or a generation/grading miss (it was retrieved but the answer lacks the keywords). I compared three configurations on the same questions. Raw results are in `evaluation/`.

| | 2,000-char chunks, top-k 5 | 1,000-char chunks, top-k 5 | 1,000-char chunks, top-k 8 |
|---|---|---|---|
| Correct passage retrieved | 81% (13/16) | 75% (12/16) | 81% (13/16) |
| Answer keyword hit rate | 94% (15/16) | 88% (14/16) | 94% (15/16) |
| Correct refusals | 3/3 | 3/3 | 3/3 |
| Overall pass | 84% (16/19) | 74% (14/19) | 79% (15/19) |
| Avg input tokens per request | 1,864 | 934 | 1,518 |
| Median latency | 1.0 s | 1.1 s | 1.0 s |

**Findings**

- **Text cleaning mattered.** The PDF extractor left ligature characters ("ﬁ") inside words such as "verifies" and "configurations". They embed differently from the plain spelling that users type, so `ingest.py` now normalizes text before chunking. The first column was run before this fix, so the chunk-size comparison is confounded with the cleaning change.
- **Smaller chunks fixed one failure and caused others.** The disaster recovery question failed with 2,000-character chunks because its short summary paragraph sat in the middle of a chunk about other topics, which diluted the embedding. With 1,000-character chunks it passes. But other short introductory or definition passages ("how many design principles", "the five questions") then began to miss, so the net effect was roughly neutral.
- **Top-k 8 with smaller chunks matches the larger-chunk setting on retrieval with about 19% fewer input tokens.** The live demo uses 1,000-character chunks with top-k 8.
- **Remaining misses share a pattern.** The unretrieved passages are short summaries or definitions from the first pages, which rank below long, repetitive best-practice sections. Questions that hinge on exact wording ("how many design principles") are a weak spot of pure vector search.

**Limitations**

- Keyword grading is crude: it cannot tell a correct answer in different words from a wrong one.
- There are only 16 answerable questions, so one question is a 6 point swing. The three configurations are within noise of each other, and the findings above are hypotheses, not proof.
- The expected-passage phrases were chosen by me, and a phrase check can miss a passage that is retrieved but worded differently.

**Next experiment (not done yet):** hybrid search that combines Postgres full-text search with the vector ranking, which should help exact-wording questions. Other options are reranking and excluding the table of contents from the index.

## What I would change for production

- **Private networking.** Put the database in private subnets and the Lambda in the VPC, with VPC endpoints for Bedrock and S3, instead of a publicly reachable database.
- **Secrets Manager** for database credentials, with rotation.
- **Real authentication.** Replace the shared API key with IAM auth, Amazon Cognito, or API Gateway with usage plans and per-key throttling.
- **Better retrieval.** Hybrid keyword plus vector search, reranking, an HNSW index on the `embedding` column and structure-aware chunking (headings and page numbers).
- **Better evaluation.** A larger question set, an LLM-based or human answer grader, and tracking results over time.
- **Bedrock Guardrails** for content filtering and PII redaction.
- **Observability.** CloudWatch alarms on errors and latency, and cost tracking per request from the logged token counts.
- **Infrastructure as code** (CDK or Terraform) and a CI pipeline for deployment.
