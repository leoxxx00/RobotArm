#!/usr/bin/env python3
from pathlib import Path

from flask import Flask, send_from_directory

HTTP_PORT = 5000
DIST = Path(__file__).resolve().parent / "dist"
app = Flask(__name__, static_folder=None)


@app.route("/api/img/<path:filename>")
def image(filename):
    return send_from_directory(DIST / "img", filename)


@app.route("/api/img/icon/<path:filename>")
def icon(filename):
    return send_from_directory(DIST / "img" / "icons", filename)


@app.route("/<path:filename>")
def asset(filename):
    return send_from_directory(DIST, filename)


@app.route("/")
def index():
    return asset("index.html")
