"""테스트 실행 시 프로젝트 루트(models.py, parsers.py, pipeline.py가 있는 위치)를
import 경로에 추가한다. tests/ 폴더 안에서 pytest를 실행해도 동작하도록 하기 위함."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
