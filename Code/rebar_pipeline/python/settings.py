# -*- coding: utf-8 -*-
"""설정 읽기 — 코드에 경로·교량 파일 이름을 박지 않기 위한 한 곳(2026-11-13).
pipeline(): data/pipeline_settings.json (Rhino 경로, 기본 형상 기준 파일, 기본 프로젝트)
project(root): <프로젝트 폴더>/project_settings.json (이 도면 세트의 shape_roles·length_notes·coping_hold 파일 이름)"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")


def _load(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


def pipeline():
    return _load(os.path.join(DATA, "pipeline_settings.json"))


def project(root):
    return _load(os.path.join(root, "project_settings.json")) if root else {}


def data_file(name):
    """data/ 안 파일의 전체 경로(이름이 비어 있으면 빈 문자열)."""
    return os.path.join(DATA, name) if name else ""
