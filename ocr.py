import sys
from rapidocr_onnxruntime import RapidOCR

rows, _ = RapidOCR(intra_op_num_threads=4, inter_op_num_threads=1)(sys.argv[1])
print("\n".join(r[1] for r in rows or []))
