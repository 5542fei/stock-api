# -*- coding: utf-8 -*-
from flask import Flask, jsonify
import datetime as dt
import re
from typing import Optional
import akshare as ak

app = Flask(__name__)

def yyyymmdd(d: dt.date) -> str:
    return d.strftime("%Y%m%d")

def guess_yesterday_trading_day(max_back=5) -> str:
    today = dt.date.today()
    d = today - dt.timedelta(days=1)
    for _ in range(max_back):
        if d.weekday() >= 5:
            d -= dt.timedelta(days=1)
            continue
        return yyyymmdd(d)
    return yyyymmdd(today - dt.timedelta(days=1))

def get_sse_a_amount_yuan(date_str: str) -> float:
    df = ak.stock_sse_deal_daily(date=date_str)
    if df is None or df.empty:
        raise RuntimeError(f"上交所概览为空，日期={date_str}")
    
    df.columns = [str(c).strip() for c in df.columns]
    if "单日情况" not in df.columns:
        possible = [c for c in df.columns if "情况" in c or "指标" in c]
        if possible:
            df.rename(columns={possible[0]: "单日情况"}, inplace=True)
        else:
            raise RuntimeError("未找到"单日情况"列")
    
    row = df[df["单日情况"].astype(str).str.contains("成交金额")]
    if row.empty:
        raise RuntimeError("未找到"成交金额"行")
    
    cols = list(df.columns)
    col_main_a = next((c for c in cols if re.search(r"主板A", c)), None)
    col_kcb = next((c for c in cols if "科创" in c), None)
    col_stock_total = next((c for c in cols if c == "股票"), None)
    
    amount_100m = 0.0
    if col_main_a:
        amount_100m += float(row.iloc[0][col_main_a])
    if col_kcb:
        amount_100m += float(row.iloc[0][col_kcb])
    
    if amount_100m == 0.0 and col_stock_total:
        amount_100m = float(row.iloc[0][col_stock_total])
    
    return amount_100m * 1e8

def _detect_amount_col_and_scale(col_name: str) -> int:
    name = col_name or ""
    if "亿元" in name:
        return int(1e8)
    if "万元" in name:
        return int(1e4)
    return 1

def get_szse_a_amount_yuan(date_str: str) -> float:
    df = ak.stock_szse_summary(date=date_str)
    if df is None or df.empty:
        raise RuntimeError(f"深交所市场总貌为空，日期={date_str}")
    
    df.columns = [str(c).strip() for c in df.columns]
    amt_col = next((c for c in df.columns if "成交金额" in c), None)
    cat_col = next((c for c in df.columns if "证券类别" in c), None)
    
    if not amt_col or not cat_col:
        raise RuntimeError("深交所表结构变更")
    
    scale = _detect_amount_col_and_scale(amt_col)
    cats = df[cat_col].astype(str)
    mask_a = (
        cats.str.contains("主板A") | 
        cats.str.contains("创业板") | 
        cats.str.contains("A股")
    ) & (~cats.str.contains("B")) & (~cats.str.contains("回购"))
    
    if not mask_a.any():
        mask_a = cats.str.contains("股票")
    
    amount_yuan = float(df.loc[mask_a, amt_col].sum()) * scale
    return amount_yuan

def get_csi300_amount_yuan(date_str: str) -> float:
    df = ak.index_zh_a_hist(
        symbol="399300", 
        period="daily",
        start_date=date_str, 
        end_date=date_str
    )
    if df is None or df.empty:
        raise RuntimeError(f"取不到沪深300指数成交额，日期={date_str}")
    
    cols = [str(c) for c in df.columns]
    amt_col = next((c for c in cols if "成交额" in c), None)
    if not amt_col:
        raise RuntimeError("指数历史数据中未找到"成交额"列")
    return float(df[amt_col].iloc[0])

def get_stock_report(target_date: Optional[str] = None) -> dict:
    try:
        date_str = target_date or guess_yesterday_trading_day()
        
        sse_yuan = get_sse_a_amount_yuan(date_str)
        szse_yuan = get_szse_a_amount_yuan(date_str)
        total_a_yuan = sse_yuan + szse_yuan
        hs300_yuan = get_csi300_amount_yuan(date_str)
        
        ratio = hs300_yuan / total_a_yuan if total_a_yuan > 0 else 0.0
        
        return {
            "success": True,
            "date": dt.datetime.strptime(date_str, '%Y%m%d').strftime('%Y-%m-%d'),
            "sse_amount": f"{sse_yuan / 1e8:,.2f}",
            "szse_amount": f"{szse_yuan / 1e8:,.2f}",
            "total_amount": f"{total_a_yuan / 1e8:,.2f}",
            "hs300_amount": f"{hs300_yuan / 1e8:,.2f}",
            "ratio": f"{ratio * 100:.2f}%",
            "unit": "亿元"
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }

@app.route('/')
def index():
    report = get_stock_report()
    
    if report['success']:
        html = f"""
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <title>股票行情分析</title>
            <style>
                body {{ font-family: Arial, sans-serif; max-width: 800px; margin: 50px auto; padding: 20px; background: #f5f5f5; }}
                .container {{ background: white; padding: 30px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
                h2 {{ color: #333; border-bottom: 3px solid #4CAF50; padding-bottom: 10px; }}
                .data-row {{ margin: 15px 0; padding: 10px; background: #f9f9f9; border-left: 4px solid #4CAF50; }}
                .label {{ font-weight: bold; color: #555; }}
                .value {{ color: #000; float: right; }}
                .ratio {{ font-size: 24px; color: #4CAF50; font-weight: bold; }}
            </style>
        </head>
        <body>
            <div class="container">
                <h2>📊 A股市场分析报告</h2>
                <div class="data-row">
                    <span class="label">交易日期：</span>
                    <span class="value">{report['date']}</span>
                </div>
                <div class="data-row">
                    <span class="label">上交所（A股）成交额：</span>
                    <span class="value">{report['sse_amount']} 亿元</span>
                </div>
                <div class="data-row">
                    <span class="label">深交所（A股）成交额：</span>
                    <span class="value">{report['szse_amount']} 亿元</span>
                </div>
                <div class="data-row">
                    <span class="label">A股两市成交总额：</span>
                    <span class="value">{report['total_amount']} 亿元</span>
                </div>
                <div class="data-row">
                    <span class="label">沪深300成交额：</span>
                    <span class="value">{report['hs300_amount']} 亿元</span>
                </div>
                <div class="data-row">
                    <span class="label">沪深300占比：</span>
                    <span class="value ratio">{report['ratio']}</span>
                </div>
            </div>
        </body>
        </html>
        """
        return html
    else:
        return f"<h3 style='color:red;'>错误：{report['error']}</h3>", 500

@app.route('/api')
def api():
    """JSON API 接口供 n8n 调用"""
    return jsonify(get_stock_report())

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=10000)