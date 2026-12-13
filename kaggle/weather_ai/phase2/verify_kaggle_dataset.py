"""Verify an extracted upload payload, without training or full evaluation."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from weather_ai.phase2.pipeline import main
if __name__=='__main__':
    sys.argv.insert(1,'verify-dataset'); main()
