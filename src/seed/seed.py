"""Seed the DF-Rescue reference table with MOCK disaster/resource data.

Usage:
    AWS_PROFILE=demo python src/seed/seed.py <ReferenceTableName> [region]

The table name is an output of the SAM stack (ReferenceTableName).
"""
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

import boto3

HERE = Path(__file__).parent
DATA = HERE / "reference-data.json"


def main():
    if len(sys.argv) < 2:
        print("Usage: python seed.py <ReferenceTableName> [region]")
        sys.exit(1)

    table_name = sys.argv[1]
    region = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("AWS_REGION", "us-west-2")

    ddb = boto3.resource("dynamodb", region_name=region)
    table = ddb.Table(table_name)

    data = json.loads(DATA.read_text())

    with table.batch_writer() as batch:
        for d in data["disasters"]:
            batch.put_item(Item={
                "pk": f"disaster#{d['type']}",
                "kind": "disaster",
                "type": d["type"],
                "requirements": d["requirements"],
            })
        for r in data["resources"]:
            batch.put_item(Item={
                "pk": f"resource#{r['name']}",
                "kind": "resource",
                "name": r["name"],
                "category": r["category"],
                "servesPerUnit": Decimal(str(r["servesPerUnit"])),
                "unitCostUsd": Decimal(str(r["unitCostUsd"])),
                "onHandUnits": Decimal(str(r["onHandUnits"])),
            })

    print(f"Seeded {len(data['disasters'])} disasters and "
          f"{len(data['resources'])} resources into {table_name}.")


if __name__ == "__main__":
    main()
