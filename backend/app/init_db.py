"""Explicit initialization for this independent application's database."""
from .db import Base, engine

if __name__ == '__main__':
    Base.metadata.create_all(engine)
    print('跨境物流管理系统数据库初始化完成')
