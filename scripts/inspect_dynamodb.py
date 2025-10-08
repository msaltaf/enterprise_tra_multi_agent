import os
import boto3

# Load environment variables (if not already loaded)
from dotenv import load_dotenv
load_dotenv()

table_name = os.getenv("DYNAMODB_TABLE_NAME", "tra-system")
region = os.getenv("DYNAMODB_REGION", "ap-southeast-2")

dynamodb = boto3.resource("dynamodb", region_name=region)
table = dynamodb.Table(table_name)

# Query for any assessment (pk starts with 'ASSESSMENT#')
response = table.scan(
    FilterExpression="begins_with(pk, :pkprefix)",
    ExpressionAttributeValues={":pkprefix": "ASSESSMENT#"}
)

items = response.get("Items", [])
print(f"Found {len(items)} TRA assessments in DynamoDB.")
for item in items:
    print(item)