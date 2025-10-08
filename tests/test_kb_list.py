import boto3

client = boto3.client("bedrock-agent")

paginator = client.get_paginator("list_knowledge_base_documents")
pages = paginator.paginate(
    knowledgeBaseId="UT3FFG6K49",
    dataSourceId="BELHTASFRQ"
)

all_docs = []
for page in pages:
    all_docs.extend(page.get("documentDetails", []))

print(len(all_docs), "documents")
for d in all_docs[:10]:  # peek first 10
    print(d.get("documentId"), d.get("location"), d.get("status"))