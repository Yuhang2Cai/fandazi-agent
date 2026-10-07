"""本实验专用公开合成图片服务；仅监听127.0.0.1:18189，不访问模型、后端或用户数据。"""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import json,struct,zlib,time

# 固定320×240彩色块用于可重复的PNG解码；不是业务餐图，不声称覆盖真实照片压缩复杂度。
def chunk(kind,data):
    """构造合法PNG块并写入CRC，保证每次运行图片内容相同。"""
    return struct.pack('!I',len(data))+kind+data+struct.pack('!I',zlib.crc32(kind+data)&0xffffffff)

pixels=b''.join(b'\x00'+bytes(value for x in range(320) for value in ((x//8*37)%256,(y//8*53)%256,((x+y)//8*71)%256)) for y in range(240))
IMAGE=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',320,240,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(pixels))+chunk(b'IEND',b'')
COUNTS={'requests':0,'bytes':0,'startedEpoch':time.time(),'imageBytes':len(IMAGE)}

class Handler(BaseHTTPRequestHandler):
    """仅处理本实验图片和计数查询；所有其他路径明确返回404。"""
    protocol_version='HTTP/1.1'
    def do_GET(self):
        """计数只包含图片请求，不记录URL参数、账户或任何真实业务内容。"""
        if self.path=='/metrics':
            body=json.dumps(COUNTS).encode();kind='application/json'
        elif self.path.startswith('/image.png?'):
            body=IMAGE;kind='image/png';COUNTS['requests']+=1;COUNTS['bytes']+=len(body)
        else:
            self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type',kind)
        self.send_header('Cache-Control','public, max-age=3600');self.send_header('Content-Length',str(len(body)))
        self.end_headers();self.wfile.write(body)
    def log_message(self,*args):
        """不写逐请求日志，避免测量磁盘日志成本或输出无关信息。"""
        pass

if __name__=='__main__':
    ThreadingHTTPServer(('127.0.0.1',18189),Handler).serve_forever()
