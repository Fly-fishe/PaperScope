"""Build a reproducible local dense semantic index for a selected project."""
import argparse
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app import db
from app.services.semantic_retrieval import build
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--project",type=int,required=True)
    parser.add_argument("--strategy",choices=["structural","fixed"],default="structural")
    args=parser.parse_args()
    with db.session() as conn:
        print("Indexed semantic chunks",build(conn,args.project,args.strategy))
