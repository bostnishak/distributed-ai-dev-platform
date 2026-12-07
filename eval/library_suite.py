"""The 50 best-known Python libraries a requirements document may name: does the platform install each the way an app gets
its packages (the import name mapped to its PyPI name, installed into the app's .deps), and does real code using it run in
the app's own runtime image without network?

Writes eval/reports/libraries.json: [{import, package, installed, ran, seconds, error}].
Usage: master/venv/Scripts/python eval/library_suite.py [import names...]
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "master"))

import workspace_requirements  # noqa: E402

RUNTIME = "python:3.12-slim"  # the image the platform's Python apps run in (project_run._WEB_IMAGE)
OUT = ROOT / "eval" / "reports" / "libraries.json"

# import name -> a few lines of real use; the last line must print OK
LIBS: dict[str, str] = {
    "fastapi": "from fastapi import FastAPI\na=FastAPI()\n@a.get('/x')\ndef x(): return {'v':1}\nassert '/x' in a.openapi()['paths']",
    "flask": "from flask import Flask\na=Flask('t')\n@a.get('/x')\ndef x(): return {'v':1}\nassert a.test_client().get('/x').json=={'v':1}",
    "django": "import django\nfrom django.conf import settings\nsettings.configure()\ndjango.setup()\nfrom django.utils.text import slugify\nassert slugify('Merhaba Dünya')=='merhaba-dunya'",
    "sqlalchemy": "from sqlalchemy import create_engine,text\ne=create_engine('sqlite://')\nwith e.connect() as c: assert c.execute(text('select 2+2')).scalar()==4",
    "pydantic": "from pydantic import BaseModel\nclass K(BaseModel):\n    ad:str\n    stok:int\nassert K(ad='a',stok='3').stok==3",
    "uvicorn": "import uvicorn\nassert uvicorn.Config(app='x:y').port==8000",
    "requests": "import requests\nr=requests.Request('GET','http://x/api',params={'q':1}).prepare()\nassert r.url.endswith('q=1')",
    "httpx": "import httpx\nc=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200,json={'ok':1})))\nassert c.get('http://x').json()=={'ok':1}",
    "aiohttp": "import aiohttp\nfrom aiohttp import web\napp=web.Application()\nassert app is not None",
    "numpy": "import numpy as np\nassert float(np.array([1,2,3]).mean())==2.0",
    "pandas": "import pandas as pd\nd=pd.DataFrame({'a':[1,2],'b':[3,4]})\nassert int(d.sum().sum())==10",
    "scipy": "from scipy import stats\nassert round(stats.norm.cdf(0),2)==0.5",
    "sklearn": "from sklearn.linear_model import LinearRegression\nm=LinearRegression().fit([[1],[2],[3]],[2,4,6])\nassert round(float(m.predict([[4]])[0]))==8",
    "matplotlib": "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt, io\nplt.plot([1,2]);b=io.BytesIO();plt.savefig(b,format='png');assert b.getvalue()[:4]==b'\\x89PNG'",
    "seaborn": "import seaborn as sns\nassert sns.color_palette() is not None",
    "plotly": "import plotly.graph_objects as go\nassert 'data' in go.Figure(go.Bar(y=[1,2])).to_dict()",
    "PIL": "from PIL import Image\nimport io\nb=io.BytesIO();Image.new('RGB',(4,4)).save(b,'PNG');assert Image.open(b).size==(4,4)",
    "cv2": "import cv2, numpy as np\nassert cv2.cvtColor(np.zeros((2,2,3),np.uint8),cv2.COLOR_BGR2GRAY).shape==(2,2)",
    "openpyxl": "import openpyxl,io\nw=openpyxl.Workbook();w.active['A1']=5;b=io.BytesIO();w.save(b);assert openpyxl.load_workbook(b).active['A1'].value==5",
    "xlsxwriter": "import xlsxwriter,io\nb=io.BytesIO();w=xlsxwriter.Workbook(b);w.add_worksheet().write(0,0,1);w.close();assert len(b.getvalue())>100",
    "docx": "import docx,io\nd=docx.Document();d.add_paragraph('Rapor');b=io.BytesIO();d.save(b);assert docx.Document(b).paragraphs[0].text=='Rapor'",
    "reportlab": "from reportlab.pdfgen import canvas\nimport io\nb=io.BytesIO();c=canvas.Canvas(b);c.drawString(10,10,'x');c.save();assert b.getvalue()[:4]==b'%PDF'",
    "fitz": "import fitz\nd=fitz.open();d.new_page();assert len(d)==1",
    "pypdf": "from pypdf import PdfWriter\nimport io\nw=PdfWriter();w.add_blank_page(100,100);b=io.BytesIO();w.write(b);assert b.getvalue()[:4]==b'%PDF'",
    "bs4": "from bs4 import BeautifulSoup\nassert BeautifulSoup('<p>a</p>','html.parser').p.text=='a'",
    "lxml": "from lxml import etree\nassert etree.fromstring('<a><b>1</b></a>').findtext('b')=='1'",
    "yaml": "import yaml\nassert yaml.safe_load('a: 1')=={'a':1}",
    "jinja2": "from jinja2 import Template\nassert Template('Merhaba {{ad}}').render(ad='Ali')=='Merhaba Ali'",
    "markdown": "import markdown\nassert markdown.markdown('# A').startswith('<h1')",
    "dateutil": "from dateutil import parser\nassert parser.parse('2026-12-05').day==5",
    "pytz": "import pytz\nassert pytz.timezone('Europe/Istanbul').zone=='Europe/Istanbul'",
    "arrow": "import arrow\nassert arrow.get('2026-12-05').shift(days=1).day==6",
    "bcrypt": "import bcrypt\nh=bcrypt.hashpw(b'sifre',bcrypt.gensalt(4));assert bcrypt.checkpw(b'sifre',h)",
    "jwt": "import jwt\nt=jwt.encode({'u':1},'k',algorithm='HS256');assert jwt.decode(t,'k',algorithms=['HS256'])=={'u':1}",
    "cryptography": "from cryptography.fernet import Fernet\nf=Fernet(Fernet.generate_key());assert f.decrypt(f.encrypt(b'x'))==b'x'",
    "passlib": "from passlib.hash import pbkdf2_sha256\nh=pbkdf2_sha256.hash('s');assert pbkdf2_sha256.verify('s',h)",
    "dotenv": "from dotenv import dotenv_values\nimport io\nassert dotenv_values(stream=io.StringIO('A=1'))=={'A':'1'}",
    "click": "import click\nfrom click.testing import CliRunner\n@click.command()\ndef c(): click.echo('ok')\nassert CliRunner().invoke(c).output=='ok\\n'",
    "rich": "from rich.console import Console\nc=Console(record=True);c.print('a');assert 'a' in c.export_text()",
    "tqdm": "from tqdm import tqdm\nassert sum(tqdm(range(3),disable=True))==3",
    "loguru": "from loguru import logger\nlogger.info('x')",
    "redis": "import redis\nassert redis.Redis(host='x').connection_pool is not None",
    "pymongo": "from bson import ObjectId\nassert len(str(ObjectId()))==24",
    "psycopg2": "import psycopg2\nassert psycopg2.extensions is not None",
    "pymysql": "import pymysql\nassert pymysql.connections is not None",
    "networkx": "import networkx as nx\ng=nx.DiGraph([(1,2),(2,3)]);assert list(nx.topological_sort(g))==[1,2,3]",
    "sympy": "import sympy as s\nx=s.symbols('x');assert s.solve(x**2-4,x)==[-2,2]",
    "nltk": "from nltk.tokenize import wordpunct_tokenize\nassert wordpunct_tokenize('a b')==['a','b']",
    "qrcode": "import qrcode\nassert qrcode.make('x').size[0]>0",
    "marshmallow": "from marshmallow import Schema,fields\nclass S(Schema):\n    a=fields.Int()\nassert S().load({'a':'3'})=={'a':3}",
    "apscheduler": "from apscheduler.schedulers.background import BackgroundScheduler\ns=BackgroundScheduler();s.add_job(lambda:0,'interval',seconds=60);assert len(s.get_jobs())==1",
    "websockets": "import websockets\nassert websockets.__version__",
}


def _run(args: list[str], seconds: int) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=seconds, encoding="utf-8", errors="replace")


def check(name: str) -> dict:
    package = workspace_requirements._PIP_NAMES.get(name, name)  # the platform's own mapping
    began = time.monotonic()
    row = {"import": name, "package": package, "installed": False, "ran": False, "error": ""}
    with tempfile.TemporaryDirectory(prefix="libsuite_") as tmp:
        deps = Path(tmp) / "deps"
        deps.mkdir()
        done = _run(["docker", "run", "--rm", "-v", f"{deps}:/deps", "-e", "PIP_DISABLE_PIP_VERSION_CHECK=1", RUNTIME,
                     "pip", "install", "-q", "--no-cache-dir", "--target", "/deps", package], 600)
        row["installed"] = done.returncode == 0
        if not row["installed"]:
            row["error"] = (done.stderr.strip().splitlines() or ["?"])[-1][:300]
        else:
            code = LIBS[name] + "\nprint('OK')"
            done = _run(["docker", "run", "--rm", "--network", "none", "-v", f"{deps}:/deps:ro", "-e", "PYTHONPATH=/deps", "-e", "MPLCONFIGDIR=/tmp",
                         RUNTIME, "python", "-c", code], 300)
            row["ran"] = done.returncode == 0 and done.stdout.strip().endswith("OK")
            if not row["ran"]:
                row["error"] = (done.stderr.strip().splitlines() or ["?"])[-1][:300]
    row["seconds"] = round(time.monotonic() - began)
    return row


def main() -> None:
    names = sys.argv[1:] or list(LIBS)
    rows = []
    for name in names:
        row = check(name)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    old = {r["import"]: r for r in json.loads(OUT.read_text(encoding="utf-8"))} if OUT.is_file() else {}
    old.update({r["import"]: r for r in rows})
    OUT.write_text(json.dumps(list(old.values()), ensure_ascii=False, indent=1), encoding="utf-8")
    good = sum(r["ran"] for r in old.values())
    print(f"{good}/{len(old)} kütüphane kuruldu ve gerçek kodla çalıştı")


if __name__ == "__main__":
    main()
