"""渲染层：事件列表页 + 事件详情页（矩阵 / 时间线 / 地点）。"""
from __future__ import annotations

import html
import json
from collections import Counter, defaultdict
from datetime import datetime

from .cluster import COUNTRIES, classify_domain, detect_countries
from .common import OUT, EVENTS_OUT, ROOT, parse_dt, to_local, jaccard, tokens, now_cn
from .entities import entity_anchors
from .worldmap import WORLD_MAP_PATHS

CSS = """
*{box-sizing:border-box}
body{margin:0 auto;padding:0 14px 48px;font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif;
     color:#1e293b;background:#fff;max-width:820px;-webkit-text-size-adjust:100%}
header{padding:20px 0 12px;border-bottom:1px solid #e2e8f0}
h1{font-size:21px;margin:0 0 6px}
h2{font-size:16px;margin:26px 0 8px;color:#334155}
h3{font-size:13px;margin:16px 0 6px;color:#64748b;font-weight:600;letter-spacing:.5px}
.sub{color:#64748b;font-size:13px}
.stats{font-size:12px;color:#64748b;margin-top:6px}
a{color:#1d4ed8;text-decoration:none}
.ev{display:block;padding:12px 0;border-bottom:1px solid #f1f5f9;color:inherit}
.ev:hover{background:#f8fafc}
.ev .rank{display:inline-block;min-width:26px;color:#94a3b8;font-variant-numeric:tabular-nums}
.ev .t{font-weight:600;font-size:16px;line-height:1.45}
.ev .m{font-size:12.5px;color:#64748b;margin-top:4px}
.chip{display:inline-block;background:#f1f5f9;color:#475569;font-size:11.5px;padding:1px 7px;
      border-radius:10px;margin:3px 4px 0 0}
.chip.c{background:#fff7ed;color:#c2410c}
.badge{display:inline-block;padding:1px 7px;border-radius:4px;color:#fff;font-size:11.5px;background:#0f766e}
table{border-collapse:collapse;width:100%;font-size:13px;margin:6px 0}
th,td{border:1px solid #e2e8f0;padding:5px 7px;text-align:left}
th{background:#f8fafc;font-weight:600;color:#334155}
td.n{text-align:center;font-variant-numeric:tabular-nums}
.tl{list-style:none;padding:0;margin:0;font-size:14px}
.tl li{padding:7px 0;border-left:2px solid #e2e8f0;padding-left:12px;position:relative}
.tl li:before{content:"";position:absolute;left:-5px;top:13px;width:8px;height:8px;border-radius:50%;background:#38bdf8}
.tl .when{color:#64748b;font-size:12px;margin-right:6px}
.tl .src{color:#0f766e;font-size:12.5px;margin-left:4px}
.reports{font-size:14px}
.reports li{margin:8px 0}
.reports .meta{font-size:12px;color:#64748b}
.map{margin:8px 0}
.map text{font-size:9px;fill:#475569}
.empty{color:#94a3b8;padding:24px 0}
.back{font-size:14px;display:inline-block;margin:14px 0}
.tabs{display:flex;gap:8px;margin:18px 0 6px;position:sticky;top:0;background:#fff;padding:8px 0;z-index:5}
.tab{padding:6px 14px;border:1px solid #e2e8f0;border-radius:16px;background:#f8fafc;font-size:14px;cursor:pointer;color:#334155}
.tab.active{background:#0f766e;color:#fff;border-color:#0f766e}
.pane{display:none}
.pane.active{display:block}
.tagbar{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 8px}
.tagb{padding:3px 10px;border:1px solid #e2e8f0;border-radius:12px;background:#fff;font-size:12.5px;cursor:pointer;color:#475569}
.tagb.active{background:#0f766e;color:#fff;border-color:#0f766e}
h3{font-size:13px;margin:14px 0 4px;color:#64748b;font-weight:600;letter-spacing:.5px}
.ai-li{font-size:14px;margin:5px 0;line-height:1.6}
.ai-li ul{margin:4px 0}
.follow-btn{display:inline-block;padding:7px 16px;border-radius:18px;background:#0f766e;color:#fff;
            font-size:14px;font-weight:600;text-decoration:none;margin:6px 0 2px;border:none;cursor:pointer;font-family:inherit}
.follow-btn[disabled]{opacity:.55;cursor:wait}
.follow-btn.ghost{background:#64748b}
.follow-note{font-size:12px;color:#94a3b8;margin-left:8px}
.follow-fallback{font-size:12px;color:#94a3b8;margin-left:8px}
.gh-modal{position:fixed;inset:0;background:rgba(15,23,42,.45);z-index:120;display:flex;align-items:flex-start;justify-content:center;padding:24px 12px;overflow:auto}
.gh-modal[hidden]{display:none}
.gh-box{background:#fff;border-radius:12px;max-width:440px;width:100%;padding:18px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
.gh-box h3{margin:0 0 8px;font-size:16px;color:#0f172a}
.gh-box input{width:100%;padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;font:13px/1.4 monospace;margin:8px 0}
.gh-box .gh-actions{display:flex;gap:8px;margin-top:8px}
details{margin:10px 0}
summary{cursor:pointer;color:#64748b;font-size:14px;padding:4px 0}
footer{margin-top:26px;font-size:12px;color:#94a3b8;border-top:1px solid #e2e8f0;padding-top:12px;line-height:1.9}
.region-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:10px;margin:8px 0}
.region-card{border:1px solid #e2e8f0;border-radius:8px;padding:10px 12px;background:#fff}
.region-card h4{margin:0 0 6px;font-size:14px;color:#0f172a}
.region-card .rim{font-size:11px;color:#94a3b8;font-weight:400}
.tr{font-size:12px;color:#475569;margin-top:2px;line-height:1.45}
.rsum{font-size:11.5px;color:#94a3b8;margin-top:1px;line-height:1.45}
.region-card ul{list-style:none;padding:0;margin:0}
.region-card li{padding:7px 0;border-top:1px dashed #e2e8f0;font-size:13.5px;line-height:1.45}
.region-card li:first-child{border-top:none}
.region-card .rmeta{display:block;font-size:11.5px;color:#94a3b8;margin-top:2px}
.region-card a{color:#1e293b}
.map-tools{display:flex;flex-wrap:wrap;gap:10px;align-items:center;font-size:12.5px;color:#475569;margin:6px 0}
.map-tools label{display:inline-flex;align-items:center;gap:4px;cursor:pointer}
.map-layout{display:grid;grid-template-columns:minmax(0,1fr) 230px;gap:12px;align-items:start}
.map-side{position:sticky;top:10px;max-height:430px;overflow:auto;border:1px solid #e2e8f0;border-radius:8px;padding:8px;background:#fff;display:flex;flex-direction:column;gap:6px}
.map-side .side-title{font-size:12px;color:#475569;font-weight:600;margin:4px 0 2px}
.side-hint{font-weight:400;color:#64748b;font-size:11.5px;margin-left:4px}
.map-side .map-panel{max-height:200px;overflow:auto;min-height:36px;border-bottom:1px solid #e2e8f0;padding-bottom:4px}
.map-side .region-btns{max-height:190px;overflow:auto;padding-right:2px}
.map-panel .ev{padding:8px 0;border-bottom:1px solid #f1f5f9}
.map-panel a.ev-link{display:block;color:#1e293b;font-size:13px;line-height:1.4;padding:4px 0}
.map-panel a.ev-link:hover{color:#0f766e}
.region-btns{display:flex;flex-wrap:wrap;gap:5px;margin-bottom:8px}
.region-btn{border:1px solid #e2e8f0;background:#f8fafc;color:#334155;border-radius:12px;padding:3px 8px;font-size:12px;cursor:pointer}
.region-btn.active{background:#0f766e;color:#fff;border-color:#0f766e}
.hot-country{cursor:pointer}
.hot-country:focus circle{stroke:#0f766e;stroke-width:2}
.table-wrap{overflow-x:auto}
h2[id],header[id]{scroll-margin-top:58px}
#reports{padding-bottom:8px}
.event-nav{margin-bottom:4px}
.topnav{position:sticky;top:0;z-index:35;display:flex;gap:6px;overflow-x:auto;padding:8px 0;margin:6px 0 2px;background:rgba(255,255,255,.97);border-bottom:1px solid #e2e8f0;white-space:nowrap}
.topnav a{font-size:12.5px;color:#0f766e;border:1px solid #e2e8f0;border-radius:14px;padding:3px 10px;text-decoration:none;background:#fff}
.topnav a:hover{background:#f0fdfa}
.nav-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0 2px}
.nav-label{font-size:11.5px;color:#94a3b8;white-space:nowrap;font-weight:600}
.nav-row .topnav,.nav-row .sec-tabs{flex:1;min-width:0;margin:0}
.top-hot .ev{padding:9px 0}
.ev .zh, .reports .zh, .tl .zh{font-size:12.5px;color:#64748b;margin-top:2px;line-height:1.45}
.zh-title{font-size:14px;color:#475569;margin:0 0 5px;font-weight:500}
.sec-tabs{position:sticky;top:0;z-index:36;display:flex;flex-wrap:wrap;gap:7px;padding:8px 9px;margin:6px 0 8px;background:#f1f5f9;border:2px solid #cbd5e1;border-radius:10px;box-shadow:0 2px 5px rgba(15,23,42,.06)}
.sec-tabs::before{content:"点击切换：";font-size:11.5px;color:#64748b;align-self:center;font-weight:600}
.sec-tab{border:2px solid #cbd5e1;background:#fff;color:#334155;border-radius:15px;padding:6px 12px;font-size:12.5px;font-weight:650;cursor:pointer;box-shadow:0 1px 2px rgba(15,23,42,.05)}
.sec-tab:hover{border-color:#0f766e;color:#0f766e}
.sec-tab.active{background:#0f766e;color:#fff;border-color:#0f766e;box-shadow:0 3px 8px rgba(15,118,110,.25)}
.ev-pane{display:none}.ev-pane.active{display:block}
.sec-pane{display:none}.sec-pane.active{display:block}
.pager{display:flex;align-items:center;gap:8px;margin:8px 0;font-size:12.5px;color:#64748b}
.pager button{border:1px solid #e2e8f0;background:#fff;border-radius:10px;padding:3px 10px;font-size:12.5px;cursor:pointer;color:#0f766e}
.pager button[disabled]{opacity:.4;cursor:default}
.tr-btn{margin-left:6px;padding:2px 7px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;color:#0f766e;font-size:12px;cursor:pointer;white-space:nowrap}
.tr-btn:hover{border-color:#0f766e}.tr-box{margin:4px 0;padding:5px 8px;background:#f0fdfa;border-left:3px solid #0f766e;color:#134e4a;font-size:13px;line-height:1.5}
body.page-wide{max-width:1180px}
body.page-medium{max-width:980px}
.home-page .topnav{position:static}
.global-map{margin:14px 0 20px;padding:14px 16px 10px;border:1px solid #e2e8f0;border-radius:14px;
            background:#fff;color:#0f172a;box-shadow:0 1px 2px rgba(15,23,42,.03)}
.global-map .map-head{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:0 0 4px}
.global-map .map-head h2{margin:0;font-size:18px;color:#0f172a}
.global-map .map-tools{margin:5px 0 8px}
.global-map .map-layout{grid-template-columns:minmax(0,1fr) 270px}
.global-map .map-layout>div:first-child{border:1px solid #e2e8f0;border-radius:10px;overflow:hidden;background:#f8fafc}
.global-map .map{display:block;border-radius:10px}
.global-map .map-side{max-height:460px;background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:8px;color:#0f172a}
.global-map .region-btn{background:#fff;border:1px solid #cbd5e1;color:#334155;border-radius:999px;padding:3px 9px;font-size:12px;cursor:pointer;transition:background .12s,border-color .12s,color .12s}
.global-map .region-btn:hover{background:#f0fdfa;border-color:#5eead4;color:#0f766e}
.global-map .region-btn.active{background:#0f766e;color:#fff;border-color:#0f766e}
.global-map .map-panel{max-height:200px;overflow:auto;min-height:36px;border-bottom:1px solid #e2e8f0;padding-bottom:4px}
.global-map .map-panel .ev-link{display:block;padding:4px 6px;margin:2px 0;border-radius:6px;color:#1e293b;font-size:12.5px;line-height:1.45}
.global-map .map-panel .ev-link:hover{background:#f0fdfa;color:#0f766e;text-decoration:underline}
.global-map .hot-country{cursor:pointer;outline:none}
.global-map .hot-marker{transition:fill .12s,stroke .12s}
.global-map .hot-country:hover .hot-marker{fill:#ea580c;stroke:#9a3412;stroke-width:1.5}
.global-map .hot-country.selected .hot-marker{fill:#dc2626;stroke:#7c2d12;stroke-width:2}
.global-map .hot-label{font-size:10.5px;fill:#334155;font-weight:600;paint-order:stroke;stroke:#fff;stroke-width:2.5px;stroke-linejoin:round;pointer-events:none}
.global-map .hot-label.secondary{opacity:0;transition:opacity .12s}
.global-map .hot-country:hover .hot-label.secondary,.global-map .hot-country.selected .hot-label.secondary,.global-map .hot-country:focus .hot-label.secondary{opacity:1}
.global-map .ev-label{fill:#334155;font-weight:600;paint-order:stroke;stroke:#fff;stroke-width:2px}
.map-event-link .ev-marker{cursor:pointer;transition:opacity .12s}
.map-event-link:hover .ev-marker{opacity:1}
.map-event-link:focus .ev-marker{outline:none;stroke:#0f766e;stroke-width:2px}
.home-dashboard{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;align-items:stretch;margin:16px 0 4px}
.panel.dash-panel{display:flex;flex-direction:column;min-width:0;min-height:620px;padding:12px 14px}
.panel.dash-panel.media-hot-panel,.panel.dash-panel.media-panel{background:#f0fdfa;border-color:#99f6e4}
.panel.dash-panel.community-hot-panel,.panel.dash-panel.events-panel{background:#fff7ed;border-color:#fed7aa}
.dash-panel h2{display:flex;align-items:center;gap:6px;margin:0 0 4px;font-size:16px}
.panel-meta{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:2px 0 4px}
.event-region-badge{background:#b45309!important}
.hot-list,.global-list{flex:1;min-width:0}
.hot-list .ev,.global-list .global-item{padding:7px 0;border-bottom:1px dashed rgba(15,118,110,.16);background:transparent;border-radius:0}
.community-hot-panel .hot-list .ev,.events-panel .global-list .global-item{border-bottom-color:rgba(180,83,9,.18)}
.hot-list .ev:last-child,.global-list .global-item:last-child{border-bottom:0}
.events-panel .global-item.event-hot{background:transparent;border:0;border-bottom:1px dashed rgba(180,83,9,.18);border-radius:0;margin:0;padding:7px 0;border-left:0}
.events-panel .global-list .event-hot:last-child{border-bottom:0}
.events-panel .global-item.event-hot .gt{display:block;overflow:visible;font-size:13px;line-height:1.5;font-weight:600}
.dash-panel .ev .t{font-size:13px;line-height:1.45;overflow-wrap:anywhere}
.dash-panel .ev .m,.dash-panel .global-item .gm{font-size:11px;line-height:1.45}
.dash-global-head{grid-column:1/-1;margin-top:2px}
.dash-global-title{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap}
.dash-global-title h2{margin:0;font-size:18px}
.dash-global-head .region-tabs{margin:8px 0 0}
.global-pairs{grid-column:1/-1;display:grid;gap:16px}
.global-pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;align-items:stretch}
.global-pair[hidden]{display:none}
@media (max-width:900px){.home-dashboard{grid-template-columns:1fr}.global-pair{grid-template-columns:1fr}}
.home-grid{display:grid;grid-template-columns:minmax(0,1.12fr) minmax(0,.88fr);gap:16px;align-items:stretch;margin:16px 0 4px}
.home-grid>.panel{display:flex;flex-direction:column;min-width:0;height:100%}
.home-col{min-width:0}
.panel{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:14px 16px;
       box-shadow:0 1px 2px rgba(15,23,42,.03)}
.panel h2{font-size:16px;margin:0 0 8px}
.panel h3{font-size:12px;letter-spacing:.4px;color:#64748b;margin:14px 0 4px}
.panel h3:first-of-type{margin-top:0}
.panel .ev{padding:9px 0}
.panel .ev .t{font-size:14.5px}
.panel .ev .m{font-size:11.8px;line-height:1.5}
.panel .empty{padding:12px 0;font-size:13px}
.section-head{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin:26px 0 8px}
.section-head h2{margin:0}
.topic-tabs{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 12px}
.topic-tab{padding:6px 14px;border:1px solid #cbd5e1;border-radius:16px;background:#fff;font-size:13px;
           cursor:pointer;color:#334155;font-family:inherit}
.topic-tab.active{background:#0f766e;color:#fff;border-color:#0f766e}
.topic-pane{display:none}.topic-pane.active{display:block}
.topic-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));gap:12px;align-items:stretch;grid-auto-rows:1fr}
.topic-grid .ev{border:1px solid #e2e8f0;border-radius:12px;padding:12px 14px;background:#fff;border-bottom:1px solid #e2e8f0;height:100%;display:flex;flex-direction:column;min-width:0}
.topic-grid .ev .t{font-size:15px}
.topic-grid .ev .m{line-height:1.6}
.region-tabs{display:flex;flex-wrap:wrap;gap:5px;margin:8px 0 10px}
.region-tab{border:1px solid #cbd5e1;background:#fff;color:#334155;border-radius:999px;padding:4px 9px;font-size:12px;line-height:1.4;cursor:pointer;font-family:inherit}
.region-tab:hover{background:#f0fdfa;border-color:#5eead4;color:#0f766e}
.region-tab.active{background:#0f766e;color:#fff;border-color:#0f766e}
.global-regions{display:block;margin-top:0}
.global-group{border:1px solid #e2e8f0;border-left:3px solid #14b8a6;border-radius:10px;padding:9px 10px;background:#fbfdff}
.region-panel[hidden]{display:none}
.region-flow{display:block}
.region-media-block{min-width:0}
.region-media-block .global-item .gt{font-size:13px;line-height:1.5}
.region-events-block{margin-top:10px;padding-top:8px;border-top:1px solid #e2e8f0}
.local-events-list{display:block}
.local-events-list .global-item.event-hot{margin:0;padding:5px 0;border:0;border-bottom:1px dashed #e2e8f0;border-radius:0;background:transparent}
.local-events-list .global-item.event-hot:last-child{border-bottom:0}
.local-events-list .global-item.event-hot .gt{font-size:13px;line-height:1.5;display:block;overflow:visible}
.local-events-list .global-item.event-hot .gm{font-size:10.8px;color:#94a3b8;line-height:1.45}
.global-group.official{border-left-color:#d97706}
.global-region{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:5px}
.region-badge{display:inline-block;font-size:11px;font-weight:700;color:#fff;background:#0f766e;border-radius:999px;padding:2px 8px;white-space:nowrap}
.global-group.official .region-badge{background:#b45309}
.region-subhead{font-size:11.5px;font-weight:700;letter-spacing:.2px;margin:7px 0 2px;padding:2px 6px;border-radius:6px;display:inline-block}
.region-subhead.media-sub{color:#0f766e;background:#ccfbf1}
.region-subhead.event-sub{color:#9a3412;background:#ffedd5}
.global-item.event-hot{border-left:3px solid #f97316;padding-left:7px;margin:4px 0;background:#fffaf5;border-radius:0 8px 8px 0}
.region-meta{font-size:10.5px;color:#94a3b8;white-space:nowrap}
.global-item{padding:5px 0;border-bottom:1px dashed #e2e8f0}
.global-item:last-child{border-bottom:0}
.global-item .gt{font-size:13px;line-height:1.45;font-weight:600}
.global-item .gt a{color:#1e293b}
.global-item .gm{font-size:10.8px;color:#94a3b8;margin-top:2px;line-height:1.45}
.src-name{color:#475569;font-weight:600;font-size:11px}
.src-tag{display:inline-block;font-size:10.5px;line-height:1.5;color:#475569;background:#f1f5f9;
         border-radius:4px;padding:0 5px;margin-right:4px;vertical-align:1px;white-space:nowrap}
.gtr{font-size:11.5px;color:#475569;margin-top:3px;line-height:1.45}
.gtr-pending{color:#94a3b8}
.gtr-fail{cursor:pointer;color:#b45309}
.page-jumps{position:fixed;right:14px;bottom:18px;z-index:200;display:flex;flex-direction:column;gap:6px}
.page-jump{border:1px solid #cbd5e1;border-radius:999px;background:rgba(255,255,255,.94);color:#0f766e;
           padding:7px 10px;font-family:inherit;font-size:12px;font-weight:600;line-height:1.2;
           box-shadow:0 2px 8px rgba(15,23,42,.14);cursor:pointer}
.page-jump:hover{border-color:#0f766e;background:#f0fdfa}
.page-jump[disabled]{opacity:.35;cursor:default}
@media (max-width:640px){.page-jumps{right:10px;bottom:12px}.page-jump{padding:6px 8px;font-size:11px}}
.global-group details.region-more{margin:2px 0 0}
.global-group details.region-more summary{font-size:11px}
.domain-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:10px 0 4px}
.domain-card{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:12px 14px;
             box-shadow:0 1px 2px rgba(15,23,42,.03)}
.domain-card h3{margin:0 0 6px;font-size:14px;color:#0f172a;letter-spacing:0}
.domain-item{padding:7px 0;border-bottom:1px dashed #e2e8f0}
.domain-item:last-child{border-bottom:0}
.domain-item .gt{font-size:13px;line-height:1.45;font-weight:600}
.domain-item .gt a{color:#1e293b}
.domain-item .gm{font-size:10.8px;color:#94a3b8;margin-top:2px}
.domain-item .gtr{font-size:11.5px;color:#475569;margin-top:3px;line-height:1.45}
@media (max-width:760px){.domain-grid{grid-template-columns:1fr}}
.region-more{margin:8px 0 0}
.region-more summary{font-size:12.5px;color:#0f766e}
.region-list{display:grid;gap:8px;margin-top:6px}
.region-block h4{font-size:12.5px;margin:0 0 3px;color:#334155}
.region-block ul{list-style:none;padding:0;margin:0}
.region-block li{font-size:12px;padding:3px 0;border-bottom:1px dashed #f1f5f9}
.region-block li:last-child{border-bottom:0}
.region-block .rmeta{display:block;font-size:10.5px;color:#94a3b8}
.stream-card{border:1px solid #e2e8f0;border-radius:12px;padding:0 14px;background:#fff}
.stream-card .ev:last-child{border-bottom:0}
.more-panel{margin-top:26px;border:1px solid #e2e8f0;border-radius:12px;padding:10px 14px;background:#fff}
.more-panel>summary{font-size:13.5px;color:#475569;font-weight:600}
.more-panel h2{font-size:15px;margin-top:20px}
.more-panel .tabs{position:static}
@media (max-width:900px){.home-grid{grid-template-columns:1fr}}
@media (max-width:700px){.global-map .map-layout{grid-template-columns:1fr}.global-map .map-side{position:static;max-height:none}
.topic-grid{grid-template-columns:1fr}}
@media (max-width:640px){.map-layout{grid-template-columns:1fr}.map-side{position:static;max-height:none}}

/* ---- 排版自检修复：4 级文字层级、统一卡片间距、可访问性与响应式 ---- */
:root{--meta:#64748b;--meta-strong:#475569;--card-pad:12px 14px}
h1{font-size:22px}
h2{font-size:17px}
.panel h2{font-size:17px}
.stats,.sub{color:var(--meta)}
.panel .ev .m{font-size:12px;line-height:1.5}
.global-item .gm,.domain-item .gm,.region-meta,.region-block .rmeta,.region-card .rim,.region-card .rmeta{
  font-size:12px;color:var(--meta);line-height:1.5;white-space:normal}
.src-name{font-size:12px}
.src-tag{font-size:12px;line-height:1.5;padding:1px 6px;white-space:normal;max-width:100%}
.gtr,.domain-item .gtr{font-size:12px;line-height:1.5}
.empty{color:var(--meta)}
.follow-note,.follow-fallback,.nav-label{color:var(--meta)}
.nav-label{font-size:12px}
.rsum{font-size:12px;color:var(--meta)}
.global-item .gt,.domain-item .gt,.topic-grid .ev .t{font-size:14px}
.domain-card h3{font-size:12px;font-weight:700;color:var(--meta-strong);letter-spacing:.3px;margin:0 0 8px}
.region-badge{font-size:12px}
.panel,.domain-card,.topic-grid .ev,.stream-card{padding:12px 14px}
.global-group{padding:10px}
.global-item{padding:7px 0}
.domain-item{padding:8px 0}
.tr-btn{min-height:32px;display:inline-flex;align-items:center;padding:4px 9px}
.topic-tab{min-height:32px}
.page-jump{min-height:32px;padding:8px 11px}
details summary{padding:5px 0;font-size:12px}
.global-group details.region-more summary{font-size:12px}
a:focus-visible,button:focus-visible,summary:focus-visible,input:focus-visible,textarea:focus-visible{
  outline:2px solid #0f766e;outline-offset:2px}
.global-item .gt a,.domain-item .gt a,.topic-grid .m a,.ev .t,.gtr,.src-tag{
  overflow-wrap:anywhere;word-break:break-word}
.topic-headline{display:flex;align-items:flex-start;gap:6px}
.topic-headline a{flex:1 1 auto;min-width:0}
.topic-headline .tr-btn{flex:0 0 auto;white-space:nowrap;margin-left:0}
.gtr-row{display:flex;align-items:flex-start;gap:6px;flex-wrap:wrap;margin-top:3px}
.gtr-row .gtr{flex:1 1 150px;min-width:0;margin-top:0}
.gtr-row .gtr-btn{flex:0 0 auto;margin-left:0;font-size:12px;padding:3px 8px;white-space:nowrap}
.gtr-row.compact-gtr{align-items:center;gap:4px;margin-top:2px}
.gtr-row.compact-gtr .gtr{flex:1 1 auto;font-size:11px;line-height:1.4}
.gtr-row.compact-gtr .gtr:empty{display:none}
.gtr-row.compact-gtr .gtr-btn{font-size:11px;padding:1px 7px;line-height:1.55;border-radius:6px;color:#0f766e;background:#fff;border:1px solid #cbd5e1}
.gtr-row.compact-gtr:has(.gtr:empty){justify-content:flex-end}
.topic-source{font-size:12px;line-height:1.5;color:var(--meta);margin-top:2px}
.topic-source .src-name{font-weight:600}
.domain-more{margin-top:6px;border-top:1px dashed #e2e8f0;padding-top:4px}
.domain-more summary{font-size:12px;color:#0f766e;padding:6px 0}
.region-more-btn{display:inline-block;margin:4px 0 0;border:1px solid #cbd5e1;border-radius:8px;background:#fff;color:#0f766e;font-size:12px;padding:4px 9px;cursor:pointer;font-family:inherit}
.region-more-btn:hover{border-color:#0f766e;background:#f0fdfa}
.region-modal{position:fixed;inset:0;background:rgba(15,23,42,.45);z-index:300;display:flex;align-items:flex-start;justify-content:center;padding:24px 12px;overflow:auto}
.region-modal[hidden]{display:none}
.region-modal-box{background:#fff;border-radius:14px;max-width:720px;width:100%;max-height:86vh;display:flex;flex-direction:column;box-shadow:0 14px 40px rgba(15,23,42,.25);overflow:hidden}
.region-modal-head{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 16px;border-bottom:1px solid #e2e8f0;position:sticky;top:0;background:#fff;z-index:1}
.region-modal-head strong{font-size:15px;color:#0f172a}
.region-modal-close{border:1px solid #cbd5e1;border-radius:10px;background:#fff;color:#334155;font-size:12px;padding:6px 10px;cursor:pointer;font-family:inherit;white-space:nowrap}
.region-modal-close:hover{border-color:#0f766e;color:#0f766e}
.region-modal-body{padding:4px 16px 14px;overflow:auto}
.hot-section{border-radius:10px;padding:10px 12px 4px;margin:10px 0 0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:14px;align-items:start}
.hot-section>h3,.hot-section>.hot-desc,.hot-section>.empty{grid-column:1/-1}
.hot-media{background:#f8fafc;border-left:3px solid #0f766e}
.hot-community{background:#fff7ed;border-left:3px solid #b45309}
.hot-section h3{margin:0 0 3px;display:flex;align-items:center;gap:6px;font-size:13px;color:#0f172a;letter-spacing:0}
.hot-badge{display:inline-block;font-size:11px;line-height:1.5;border-radius:999px;padding:1px 7px;color:#fff;font-weight:700}
.hot-badge.media{background:#0f766e}
.hot-badge.community{background:#b45309}
.hot-desc{font-size:12px;color:#64748b;line-height:1.5;margin:0 0 4px}
.hot-section .ev{padding:6px 0;min-width:0}
.hot-section .ev .t{font-size:13px;line-height:1.45;overflow-wrap:anywhere}
.hot-section .gtr-row{margin-top:1px}
.hot-section .ev .m{line-height:1.45;font-size:11px}
.hot-section .region-more-btn{padding:1px 6px;margin:0 2px;font-size:11px;line-height:1.55;border-radius:6px}
@media (max-width:700px){.hot-section{grid-template-columns:1fr}}
.logic-tree{margin:10px 0 14px;padding:10px 12px;border:1px solid #e2e8f0;border-radius:10px;background:#fbfdff}
.logic-tree h3{margin:0 0 8px;font-size:13px;color:#0f172a}
.logic-tree .lt{margin-left:6px;padding-left:16px;border-left:2px solid #99f6e4}
.logic-tree .lt-node{position:relative;padding:0 0 12px}
.logic-tree .lt-node:last-child{padding-bottom:0}
.logic-tree .lt-node::before{content:"";position:absolute;left:-22px;top:4px;width:10px;height:10px;border-radius:50%;background:#0f766e;border:2px solid #fff;box-shadow:0 0 0 2px #99f6e4}
.logic-tree .lt-date{font-size:11px;color:#0f766e;font-weight:700;margin-bottom:2px}
.logic-tree .lt-title{font-size:13px;font-weight:700;color:#0f172a;margin-bottom:2px}
.logic-tree .lt-summary{font-size:12px;line-height:1.6;color:#475569}
.logic-tree .lt-ev{font-size:11px;color:#64748b;margin-top:4px;line-height:1.5}
.logic-tree .lt-ev a{color:#0f766e}
.topic-terms{margin-top:4px;line-height:1.6;overflow-wrap:anywhere}
.topic-edit{margin-top:4px}
.topic-edit summary{cursor:pointer;font-size:12px;color:#0f766e;font-weight:600}
.topic-terms-input{display:block;width:100%;box-sizing:border-box;margin:5px 0;padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font:inherit;font-size:12px;line-height:1.5;resize:vertical;min-height:48px}
.topic-edit-actions{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.topic-actions{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.topic-card .topic-actions{margin-top:auto!important;padding-top:8px;display:flex;flex-direction:column;flex-wrap:nowrap;align-items:flex-start;gap:6px;width:100%}
.topic-card .topic-manage-bar{margin-top:2px}
.follow-state{display:inline-flex;align-items:center;padding:6px 12px;border-radius:18px;background:#e2e8f0;color:#334155;font-size:13px;font-weight:600}
.follow-cancelled{display:inline-flex;align-items:center;padding:6px 12px;border-radius:18px;background:#fff7ed;color:#b45309;font-size:13px;font-weight:600}
.history-card{border:1px solid #e2e8f0;border-radius:12px;background:#fff;padding:4px 14px}
.history-item{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;padding:10px 0;border-bottom:1px dashed #e2e8f0}
.history-item:last-child{border-bottom:0}
.history-main{min-width:0}
.history-main a{color:#1e293b;font-weight:600;overflow-wrap:anywhere}
.history-meta{font-size:12px;color:var(--meta);margin-top:2px}
.history-hide{flex:0 0 auto;border:1px solid #cbd5e1;border-radius:8px;background:#fff;color:#64748b;font-size:12px;padding:5px 9px;cursor:pointer}
.history-hide:hover{border-color:#b45309;color:#b45309}
.action-toast{position:fixed;left:14px;bottom:14px;z-index:220;max-width:min(420px,calc(100vw - 90px));padding:7px 10px;border:1px solid #cbd5e1;border-radius:8px;background:rgba(255,255,255,.96);box-shadow:0 2px 8px rgba(15,23,42,.14);font-size:12px;line-height:1.45;color:#0f766e}
.action-toast[hidden]{display:none}
.map-legend{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px}
.legend-item{display:inline-flex;align-items:center;gap:4px;white-space:nowrap}
.legend-dot{display:inline-block;width:10px;height:10px;border-radius:50%;flex:0 0 auto}
.legend-dot.ev-dot{background:#f97316}
.legend-dot.media-dot{background:#2563eb}
.legend-note{color:var(--meta)}
.topic-group-title{display:flex;align-items:center;gap:8px;margin:16px 0 8px;font-size:14px;color:#334155;letter-spacing:0}
.topic-group-title .stats{margin-top:0;font-weight:400}
.topic-manage-bar{display:flex;flex-wrap:wrap;align-items:center;gap:5px 6px;width:100%;margin-top:6px;padding-top:7px;border-top:1px dashed #e2e8f0}
.topic-manage-label{font-size:12px;color:#475569;font-weight:700}
.topic-op{display:inline-flex;align-items:center;justify-content:center;padding:3px 9px;border:1px solid #99f6e4;border-radius:7px;background:#fff;color:#0f766e;font-size:12px;font-weight:600;font-family:inherit;cursor:pointer;text-decoration:none}
.topic-op:hover{background:#f0fdfa;border-color:#0f766e}
.topic-op[disabled]{opacity:.55;cursor:wait}
.topic-op.danger{color:#b91c1c;border-color:#fecaca}
.topic-op.danger:hover{background:#fef2f2;border-color:#b91c1c}
.topic-op-pair{display:inline-flex;align-items:center;gap:4px;flex-wrap:nowrap}
.topic-manage-bar .follow-fallback{margin-left:0;font-size:11.5px}
.topic-disabled-panel{margin:14px 0 4px;padding:10px 12px;border:1px dashed #cbd5e1;border-radius:10px;background:#f8fafc}
.topic-disabled-panel h3{margin:0 0 4px;font-size:13px;color:#334155;letter-spacing:0}
.topic-disabled-list{display:grid;gap:7px;margin-top:8px}
.topic-disabled-item{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding-top:7px;border-top:1px dashed #e2e8f0;font-size:13px}
.topic-disabled-item:first-child{padding-top:0;border-top:0}
.topic-disabled-item .t{font-weight:600;color:#334155}
@media (max-width:700px){
  .global-map .map-side{max-height:260px;overflow:auto}
}
@media (max-width:640px){
  .tr-btn,.page-jump{min-height:40px}
}
.panel.dash-panel h2{margin:0 0 4px;font-size:16px}
.panel.dash-panel .hot-list .ev{padding:7px 0}
.panel.dash-panel .hot-list .ev .t{font-size:13px;line-height:1.45}
.panel.dash-panel .hot-list .ev .m{font-size:11px;line-height:1.45}
.panel.dash-panel .global-list .global-item{padding:7px 0}
.panel.dash-panel .global-list .global-item .gt{font-size:13px;line-height:1.5}
.hot-list,.global-list{display:flex;flex-direction:column}
.hot-list .ev,.global-list .global-item{height:146px;overflow:hidden;display:flex;flex-direction:column;justify-content:flex-start}
.hot-list .ev .t,.global-list .global-item .gt{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.hot-list .ev .m,.global-list .global-item .gm{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere}
.domain-grid{align-items:stretch;grid-auto-rows:1fr}
.domain-card{display:flex;flex-direction:column;height:100%;min-height:420px}
.domain-grid>.domain-card:nth-child(odd){background:#f0fdfa;border-color:#99f6e4}
.domain-grid>.domain-card:nth-child(even){background:#fff7ed;border-color:#fed7aa}
.topic-grid.manual-topic-grid .ev{background:#f0fdfa;border-color:#99f6e4}
.topic-grid.auto-topic-grid .ev{background:#fff7ed;border-color:#fed7aa}
.global-map .map-layout{grid-template-columns:minmax(0,1fr) 350px;align-items:stretch}
.global-map .map-layout>div:first-child{display:flex;align-items:center}
.global-map .map-side{max-height:560px;padding:0;overflow:hidden;border:1px solid #99f6e4;border-radius:14px;display:flex;flex-direction:column;gap:0;background:#fff}
.map-side-head{padding:12px 14px 10px;background:#0f766e;color:#fff}
.map-side-head .side-title{font-size:16px;color:#fff;font-weight:700;margin:0;display:flex;align-items:center;gap:6px}
.map-side-head .side-hint{color:#ccfbf1;font-weight:500;font-size:11px;background:rgba(255,255,255,.14);padding:1px 6px;border-radius:999px;margin-left:0}
.map-side-head .side-desc{font-size:11.5px;line-height:1.5;color:#d1fae5;margin-top:4px}
.global-map .map-side .region-btns{max-height:126px;overflow:auto;display:flex;flex-wrap:wrap;gap:5px;padding:8px 10px;margin:0;background:#f0fdfa;border-bottom:1px solid #ccfbf1}
.global-map .map-side .map-panel{max-height:390px;overflow:auto;padding:6px 12px 8px;border-bottom:0;min-height:120px}
.map-panel-title{font-size:14px;font-weight:700;color:#0f172a;margin:2px 0 1px}
.map-panel-sub{font-size:11px;color:#64748b;margin-bottom:2px}
.region-event-row{padding:8px 0;border-bottom:1px dashed #e2e8f0}
.region-event-row:last-child{border-bottom:0}
.region-event-title{display:flex;align-items:flex-start;gap:7px}
.region-event-rank{flex:0 0 auto;display:inline-flex;align-items:center;justify-content:center;width:19px;height:19px;margin-top:1px;border-radius:50%;background:#ccfbf1;color:#0f766e;font-size:11px;font-weight:700}
.global-map .map-side .region-event-row .ev-link{display:inline;padding:0;margin:0;font-size:13px;line-height:1.45;font-weight:600;color:#1e293b}
.region-event-row .ev-link:hover{color:#0f766e}
.region-event-meta{font-size:11px;color:#94a3b8;margin-top:2px;padding-left:26px}
.region-event-row .compact-gtr{margin-top:2px;padding-left:26px}
@media (max-width:900px){.global-map .map-layout{grid-template-columns:1fr}.global-map .map-side{max-height:none}.global-map .map-side .map-panel{max-height:420px}}
"""


def esc(s, n=None):
    s = (s or "").strip()
    if n and len(s) > n:
        s = s[:n].rstrip() + "…"
    return html.escape(s)


def _zh_line(zh, cls="zh"):
    return f'<div class="{cls}">中文：{esc(zh)}</div>' if zh else ""


def _fmt_local(s):
    dt = parse_dt(s) if s else None
    return to_local(dt) if dt else (s or "")[:16].replace("T", " ")


_TR_SCRIPT = r"""
<script>
(function(){
  var LS='news_tr_cache_v1', MIN_INTERVAL=1200, lastCall=0;
  var cache={}; try{cache=JSON.parse(localStorage.getItem(LS)||'{}')||{};}catch(e){}
  function save(){try{localStorage.setItem(LS,JSON.stringify(cache));}catch(e){}}
  function bad(z){return !z || /INVALID SOURCE|QUOTA|MYMEMORY WARNING|NO QUERY SPECIFIED|LANGUAGE PAIR|'AUTO'|Too Many Requests/i.test(String(z));}
  Object.keys(cache).forEach(function(k){if(bad(cache[k])) delete cache[k];}); save();
  function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}
  function detect(text){
    if(/[\u3040-\u30ff]/.test(text)) return 'ja';
    if(/[\uac00-\ud7af]/.test(text)) return 'ko';
    if(/[\u0600-\u06ff]/.test(text)) return 'ar';
    if(/[\u0590-\u05ff]/.test(text)) return 'he';
    if(/[\u0400-\u04ff]/.test(text)) return 'ru';
    if(/[\u0e00-\u0e7f]/.test(text)) return 'th';
    if(/[\u0900-\u097f]/.test(text)) return 'hi';
    return 'en';
  }
  function google(text){
    return fetch('https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=zh-CN&dt=t&q='+encodeURIComponent(text.slice(0,450)),{cache:'no-store'})
      .then(function(r){ if(!r.ok) throw new Error('google '+r.status); return r.json(); })
      .then(function(data){
        var segs=(Array.isArray(data)&&Array.isArray(data[0]))?data[0]:[];
        var z=segs.map(function(s){return Array.isArray(s)&&typeof s[0]==='string'?s[0]:'';}).join('').trim();
        if(bad(z)) throw new Error('google empty'); return z;
      });
  }
  function mymemory(text){
    var pair=detect(text)+'|zh-CN';
    return fetch('https://api.mymemory.translated.net/get?q='+encodeURIComponent(text.slice(0,400))+'&langpair='+encodeURIComponent(pair),{cache:'no-store'})
      .then(function(r){ if(!r.ok) throw new Error('mymemory '+r.status); return r.json(); })
      .then(function(j){ var z=j&&j.responseData&&j.responseData.translatedText; if(bad(z)||(j&&j.quotaFinished)) throw new Error('mymemory'); return z; });
  }
  var queue=[], active=false;
  function drain(){
    if(active||!queue.length) return; active=true;
    var job=queue.shift();
    var wait=Math.max(0, MIN_INTERVAL-(Date.now()-lastCall));
    setTimeout(function(){
      lastCall=Date.now();
      google(job.text).catch(function(){ return sleep(MIN_INTERVAL).then(function(){ lastCall=Date.now(); return mymemory(job.text); }); })
        .then(function(z){ cache[job.key]=z; save(); job.resolve(z); }, function(err){ job.reject(err); })
        .then(function(){ active=false; drain(); });
    }, wait);
  }
  var EWTr={
    cached:function(text){ var key='t:'+text; return cache[key]||''; },
    translate:function(text){
      var key='t:'+text;
      if(cache[key]) return Promise.resolve(cache[key]);
      return new Promise(function(resolve,reject){ queue.push({text:text,key:key,resolve:resolve,reject:reject}); drain(); });
    }
  };
  window.EWTr=EWTr;
  function addBtn(el,text,key){
    if(el.dataset.trDone)return; el.dataset.trDone='1';
    var btn=document.createElement('button'); btn.type='button'; btn.className='tr-btn'; btn.textContent='点击翻译';
    var box=document.createElement('div'); box.className='tr-box'; box.hidden=true;
    function show(z){box.textContent='中文：'+z; box.hidden=false; btn.textContent='收起翻译';}
    if(cache[key]){show(cache[key]);}
    btn.addEventListener('click',function(e){
      e.preventDefault(); e.stopPropagation();
      if(cache[key]){box.hidden=!box.hidden; btn.textContent=box.hidden?'点击翻译':'收起翻译'; return;}
      btn.disabled=true; btn.textContent='翻译中...';
      EWTr.translate(text).then(function(z){ box.textContent='中文：'+z; box.hidden=false; btn.disabled=false; btn.textContent='收起翻译'; })
        .catch(function(){ btn.disabled=false; btn.textContent='翻译失败，重试'; });
    });
    el.insertAdjacentElement('afterend',btn); btn.insertAdjacentElement('afterend',box);
  }
  function process(){
    var nodes=document.querySelectorAll('a[target="_blank"][rel="noopener"], li > a, #overview h1, .rel-ev a.t');
    nodes.forEach(function(el){
      if(el.closest('.tr-btn,.tr-box,.back,.follow-btn,.follow-fallback,[data-tr-skip],.ai-li,.ai-sources,a.chip,code')) return;
      var text=(el.textContent||'').trim();
      if(text.length<4) return;
      if(/^[\s\[\]0-9EeCc#.,:：\-]+$/.test(text)) return;
      var hasHan=/[\u4e00-\u9fff]/.test(text), hasKana=/[\u3040-\u30ff]/.test(text), hasHangul=/[\uac00-\ud7af]/.test(text);
      if(hasHan && !hasKana && !hasHangul) return;
      addBtn(el,text,'t:'+text);
    });
  }
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded',process); else process();
})();
</script>
"""


def _head(title: str, body_class: str = "", canonical: str = "", description: str = "") -> str:
    cls = f' class="{esc(body_class)}"' if body_class else ""
    base = "https://zuoleijiang.github.io/news"
    canonical = canonical or (base + "/a/index.html")
    desc = description or ("事件观察台：全球时政、科技、社会热点事件聚合，包含全球事件地图、媒体热点、"
                           "全球头条、政治/经济/军事/外交领域头条、专题与个人关注事件流。")
    ld = json.dumps({
        "@context": "https://schema.org", "@type": "WebSite",
        "name": "事件观察台", "url": canonical, "description": desc,
        "inLanguage": "zh-CN", "isPartOf": {"@type": "WebSite", "name": "观察台", "url": base + "/"},
    }, ensure_ascii=False).replace("</", "<\\/")
    meta = (
        f'<meta name="description" content="{esc(desc)}">'
        f'<meta name="robots" content="index,follow">'
        f'<link rel="canonical" href="{esc(canonical)}">'
        f'<meta property="og:type" content="website">'
        f'<meta property="og:site_name" content="事件观察台">'
        f'<meta property="og:title" content="{esc(title)}">'
        f'<meta property="og:description" content="{esc(desc)}">'
        f'<meta property="og:url" content="{esc(canonical)}">'
        f'<meta name="twitter:card" content="summary">'
        f'<link rel="alternate" type="text/markdown" href="{base}/a/summary.md">'
        f'<link rel="alternate" type="text/plain" href="{base}/a/llms.txt">'
        f'<script type="application/ld+json">{ld}</script>'
    )
    jumps = (
        '<div class="page-jumps" aria-label="页面跳转">'
        '<button type="button" class="page-jump" data-jump="top">↑ 顶部</button>'
        '<button type="button" class="page-jump" data-jump="bottom">↓ 底部</button>'
        '</div>'
        '<script>(function(){'
        'var topBtn=document.querySelector(".page-jump[data-jump=top]");'
        'var bottomBtn=document.querySelector(".page-jump[data-jump=bottom]");'
        'function maxY(){return Math.max(0,document.documentElement.scrollHeight-window.innerHeight);}'
        'function sync(){if(topBtn)topBtn.disabled=window.scrollY<8;'
        'if(bottomBtn)bottomBtn.disabled=window.scrollY>=maxY()-8;}'
        'if(topBtn)topBtn.addEventListener("click",function(){window.scrollTo({top:0,behavior:"smooth"});});'
        'if(bottomBtn)bottomBtn.addEventListener("click",function(){window.scrollTo({top:maxY(),behavior:"smooth"});});'
        'window.addEventListener("scroll",sync,{passive:true});window.addEventListener("resize",sync);sync();'
        '})();</script>'
    )
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title>{meta}<style>{CSS}</style>{_TR_SCRIPT}</head><body{cls}>{jumps}')


def _country_zh(code: str) -> str:
    v = COUNTRIES.get(code)
    return v[0][0] if v else code


def _map_svg(occ: list[str], media: list[str], base: str = "../world.svg",
             occ_links: dict[str, str] | None = None) -> str:
    W, H = 660, 340

    def xy(code):
        v = COUNTRIES.get(code)
        if not v:
            return None
        lat, lon = v[2], v[3]
        return (lon + 180) / 360 * W, (90 - lat) / 180 * H

    parts = [f'<svg class="map" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="事件发生地与媒体所在区域分布图" style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px">',
             f'<image href="{base}" x="0" y="0" width="{W}" height="{H}" preserveAspectRatio="none"/>']
    for codes, color, rr, cls, layer, label in (
        (occ, "#f97316", 5, "ev-marker", "ev", "事件发生地"),
        (media, "#2563eb", 3.5, "media-marker", "media", "媒体所在区域"),
    ):
        for code in codes:
            p = xy(code)
            if not p:
                continue
            href = (occ_links or {}).get(code) if layer == "ev" else ""
            tip = label + "：" + _country_zh(code) + ("（点击打开事件）" if href else "")
            circle = f'<circle class="{cls}" data-layer="{layer}" cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{rr}" fill="{color}" opacity="0.85"><title>{esc(tip)}</title></circle>'
            if href:
                circle = f'<a class="map-event-link" href="{esc(href)}" aria-label="{esc(_country_zh(code) + "事件")}">{circle}</a>'
            parts.append(circle)
    for code in set(occ):
        p = xy(code)
        if p:
            parts.append(f'<text class="ev-label" data-layer="ev" x="{p[0] + 7:.1f}" y="{p[1] + 3:.1f}">{esc(_country_zh(code))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _local_map_html(occ: list[str], media: list[str], heading: str = "事件发生地与媒体点阵",
                    occ_links: dict[str, str] | None = None) -> str:
    """事件/专题/关注页顶部的局部地图：发生地橙点 + 媒体所在区域蓝点；橙点可链接事件页。"""
    return (
        f'<section class="global-map local-map" id="event-map">'
        f'<div class="map-head"><h2>{esc(heading)}</h2></div>'
        '<div class="stats map-legend">'
        '<span class="legend-item"><i class="legend-dot ev-dot" aria-hidden="true"></i>事件发生地</span>'
        '<span class="legend-item"><i class="legend-dot media-dot" aria-hidden="true"></i>媒体所在区域</span>'
        '<span class="legend-note">取消连线，避免视觉拥挤；点击橙色发生点可打开对应事件</span></div>'
        '<div class="map-tools"><label><input type="checkbox" checked data-layer-toggle="ev"> 显示事件发生地</label>'
        '<label><input type="checkbox" checked data-layer-toggle="media"> 显示媒体所在区域</label></div>'
        + _map_svg(occ, media, occ_links=occ_links) + _map_toggle_script() + '</section>')


def _github_issue_url(event_id: str, title: str) -> str:
    env = {}
    p = ROOT.parent / "github.env"
    try:
        if p.exists():
            for line in p.read_text(encoding="utf-8-sig").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    except Exception:  # noqa: BLE001
        pass
    user, repo = env.get("GITHUB_USER"), env.get("GITHUB_REPO")
    if not (user and repo):
        return ""
    from urllib.parse import quote
    t = quote(f"[follow] {event_id}")
    body = ("事件：" + title + "\n事件ID：" + event_id +
            "\n\n（提交此 issue 后，下次自动任务会把它加入关注事件）")
    return f"https://github.com/{user}/{repo}/issues/new?title={t}&body={quote(body)}"


def _github_unfollow_url(fid: int) -> str:
    env = {}
    p = ROOT.parent / "github.env"
    try:
        if p.exists():
            for line in p.read_text(encoding="utf-8-sig").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    except Exception:  # noqa: BLE001
        pass
    user, repo = env.get("GITHUB_USER"), env.get("GITHUB_REPO")
    if not (user and repo):
        return ""
    from urllib.parse import quote
    t = quote(f"[unfollow] {fid}")
    body = quote(f"取消关注事件 #{fid}（保留历史报道和 AI 分析，不再新增内容）。")
    return f"https://github.com/{user}/{repo}/issues/new?title={t}&body={body}"


def _github_refresh_url(fid: int) -> str:
    env = {}
    p = ROOT.parent / "github.env"
    try:
        if p.exists():
            for line in p.read_text(encoding="utf-8-sig").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    except Exception:  # noqa: BLE001
        pass
    user, repo = env.get("GITHUB_USER"), env.get("GITHUB_REPO")
    if not (user and repo):
        return ""
    from urllib.parse import quote
    t = quote(f"[refresh] {fid}")
    body = quote(f"更新关注事件 #{fid}：重新做跨语种召回、时间线/矩阵和 AI 六段式分析。")
    return f"https://github.com/{user}/{repo}/issues/new?title={t}&body={body}"


def _gh_owner_repo():
    env = {}
    p = ROOT.parent / "github.env"
    try:
        if p.exists():
            for line in p.read_text(encoding="utf-8-sig").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    except Exception:  # noqa: BLE001
        pass
    return env.get("GITHUB_USER", ""), env.get("GITHUB_REPO", "")


def _github_action_url(action: str, target_id) -> str:
    """无需浏览器 Token：打开预填好的 GitHub Issue 提交页。"""
    user, repo = _gh_owner_repo()
    if not (user and repo) or not action or not target_id:
        return ""
    from urllib.parse import quote
    t = quote(f"[{action}] {target_id}")
    body = quote(f"页面一键操作：{action} {target_id}")
    return f"https://github.com/{user}/{repo}/issues/new?title={t}&body={body}"


def _topic_follow_controls(tp: dict) -> str:
    tid = tp.get("id")
    if not tid:
        return ""
    if tp.get("followed"):
        action, label, cls = "unfollow-topic", "取消关注专题", "follow-btn ghost"
        state = '<span class="follow-state">已关注</span> '
        fallback_label = "无需 Token：GitHub 提交"
    elif tp.get("ever_followed") or tp.get("follow_canceled"):
        action, label, cls = "follow-topic", "重新关注专题", "follow-btn"
        state = '<span class="follow-cancelled">已取消</span> '
        fallback_label = "无需 Token：GitHub 提交"
    else:
        action, label, cls = "follow-topic", "关注专题", "follow-btn"
        state = ""
        fallback_label = "无需 Token：GitHub 提交"
    btn = (
        f'<button class="{cls} topic-follow-btn" style="padding:2px 10px;font-size:12px" '
        f'data-action="{action}" data-id="{esc(tid)}">{label}</button>')
    url = _github_action_url(action, tid)
    fallback = (f' <a class="follow-fallback" href="{esc(url)}" target="_blank" rel="noopener">'
                f'{fallback_label}</a>' if url else "")
    return state + btn + fallback


def _manual_topic_terms_html(tp: dict) -> str:
    """手动专题的关键词展示 + 内联编辑（保存后由云端 issue 更新）。"""
    if tp.get("source") != "手动创建":
        return ""
    tid = str(tp.get("id") or "")
    if not tid:
        return ""
    terms = [str(x).strip() for x in (tp.get("terms") or []) if str(x).strip()]
    shown = " · ".join(terms) if terms else "暂无关键词"
    input_id = "topic-terms-" + tid
    return (
        f'<div class="m topic-terms"><span class="topic-manage-label">关键词</span> {esc(shown)}</div>'
        f'<details class="topic-edit"><summary>编辑关键词</summary>'
        f'<textarea id="{esc(input_id)}" rows="2" class="topic-terms-input" '
        f'placeholder="关键词或别名，用逗号或换行分隔">{esc(chr(10).join(terms))}</textarea>'
        f'<div class="topic-edit-actions">'
        f'<button type="button" class="follow-btn" data-action="topic-edit" data-id="{esc(tid)}">保存关键词</button>'
        f'<span class="follow-note">最多 12 个，逗号/换行分隔；只影响后续匹配和展示</span>'
        f'</div></details>'
    )


def _topic_manage_controls(tp: dict) -> str:
    tid = tp.get("id")
    if not tid:
        return ""
    update_url = _github_action_url("update-topic", tid)
    remove_url = _github_action_url("topic-remove", tid)
    update_fb = (f'<a class="follow-fallback" href="{esc(update_url)}" target="_blank" rel="noopener" '
                 f'title="无需页面 Token：通过 GitHub Issue 提交更新">无需 Token 更新</a>'
                 if update_url else "")
    remove_fb = (f'<a class="follow-fallback" href="{esc(remove_url)}" target="_blank" rel="noopener" '
                 f'title="无需页面 Token：通过 GitHub Issue 提交停用">无需 Token 停用</a>'
                 if remove_url else "")
    return (
        '<div class="topic-manage-bar"><span class="topic-manage-label">专题管理</span>'
        f'<span class="topic-op-pair"><button type="button" class="topic-op" data-action="update-topic" '
        f'data-id="{esc(tid)}">更新专题</button>{update_fb}</span>'
        f'<span class="topic-op-pair"><button type="button" class="topic-op danger" data-action="topic-remove" '
        f'data-id="{esc(tid)}">停用专题</button>{remove_fb}</span></div>')


def _action_ui_script() -> str:
    user, repo = _gh_owner_repo()
    repo_full = f"{user}/{repo}" if user and repo else ""
    return f"""<div id="gh-modal" class="gh-modal" hidden>
<div class="gh-box"><h3>连接 GitHub（仅首次）</h3>
<p class="stats" id="gh-msg"></p>
<p class="stats">粘贴有本仓库 Issues 写权限的 GitHub Token（Fine-grained token 即可）。Token 只保存在本浏览器 localStorage，只发送到 api.github.com。<a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener">创建 Token →</a></p>
<input id="gh-token" type="password" autocomplete="off" placeholder="github_pat_... 或 ghp_...">
<div class="gh-actions"><button class="follow-btn" id="gh-save">保存并继续</button>
<button class="follow-btn ghost" id="gh-cancel">取消</button></div></div></div>
<script>
(function(){{
  var REPO = {json.dumps(repo_full)};
  var KEY = 'eventwatch_gh_token';
  var KEY_PENDING = 'eventwatch_pending_action';
  var pending = null, busy = false;
  var modal = document.getElementById('gh-modal');
  var msg = document.getElementById('gh-msg');
  var input = document.getElementById('gh-token');
  var toast = document.createElement('div');
  toast.id = 'action-toast'; toast.className = 'action-toast'; toast.hidden = true;
  document.body.appendChild(toast);
  function sleep(ms){{ return new Promise(function(r){{ setTimeout(r, ms); }}); }}
  function getToken() {{ try {{ return localStorage.getItem(KEY) || ''; }} catch(e) {{ return ''; }} }}
  function setToken(t) {{ try {{ localStorage.setItem(KEY, t); }} catch(e) {{}} }}
  function readPending() {{ try {{ return JSON.parse(localStorage.getItem(KEY_PENDING) || 'null'); }} catch(e) {{ return null; }} }}
  function writePending(v) {{ try {{ if (v) localStorage.setItem(KEY_PENDING, JSON.stringify(v)); else localStorage.removeItem(KEY_PENDING); }} catch(e) {{}} }}
  function status(text, color) {{
    var el = document.getElementById('action-status');
    if (el) {{ el.textContent = text || ''; el.style.color = color || '#0f766e'; }}
    if (toast) {{
      if (text) {{ toast.textContent = text; toast.style.color = color || '#0f766e'; toast.hidden = false; }}
      else toast.hidden = true;
    }}
  }}
  function showModal(text, btn) {{
    pending = btn; msg.textContent = text; input.value = '';
    if (modal) modal.hidden = false;
    if (input) input.focus();
  }}
  async function fetchT(url, opts, ms) {{
    var ctl = new AbortController();
    var tm = setTimeout(function(){{ ctl.abort(); }}, ms || 15000);
    try {{
      var o = Object.assign({{}}, opts || {{}});
      o.signal = ctl.signal;
      return await fetch(url, o);
    }} finally {{ clearTimeout(tm); }}
  }}
  async function fetchComments(num, tok) {{
    try {{
      var r = await fetchT('https://api.github.com/repos/' + REPO + '/issues/' + num + '/comments',
        {{headers: {{'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json'}}}}, 8000);
      if (r.ok) {{ var a = await r.json(); if (a.length) return a[a.length - 1].body || ''; }}
    }} catch(e) {{}}
    return '';
  }}
  async function waitIssue(num, tok) {{
    for (var i = 0; i < 40; i++) {{
      await sleep(3000);
      try {{
        var r = await fetchT('https://api.github.com/repos/' + REPO + '/issues/' + num,
          {{headers: {{'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json'}}}}, 8000);
        if (!r.ok) continue;
        var iss = await r.json();
        if (iss.state === 'closed') return (await fetchComments(num, tok)) || '云端已处理';
      }} catch(e) {{}}
      if (i % 3 === 0) status('云端处理中…（约 ' + ((i + 1) * 3) + ' 秒）');
    }}
    throw new Error('云端处理超时，可再次点击继续等待（不会重复提交）');
  }}
  async function runAction(btn) {{
    if (!REPO) {{ status('未配置 GitHub 仓库', '#b45309'); return; }}
    if (busy) {{ status('已有操作正在处理，请稍候…', '#b45309'); return; }}
    var tok = getToken();
    if (!tok) {{
      showModal('首次使用需连接 GitHub：粘贴 Token 后会自动继续本次操作。', btn);
      return;
    }}
    if (btn.dataset.completed === '1') {{ status('操作已完成，请刷新页面查看最新状态'); return; }}
    var action = btn.dataset.action, id = btn.dataset.id;
    var issueTitle, issueBody;
    if (action === 'topic-add' || action === 'topic-suggest') {{
      var nameEl = document.getElementById('new-topic-name');
      var termsEl = document.getElementById('new-topic-terms');
      var name = (nameEl && nameEl.value || '').trim();
      var terms = (termsEl && termsEl.value || '').trim();
      if (!name) {{ status('请先填写专题名称', '#b45309'); return; }}
      if (action === 'topic-suggest') {{
        issueTitle = '[topic-suggest] ' + name;
        issueBody = '页面请求 AI 关键词建议';
      }} else {{
        issueTitle = '[topic-add] ' + name;
        issueBody = 'terms: ' + terms;
      }}
    }} else if (action === 'topic-edit') {{
      if (!id) {{ status('缺少专题 ID', '#b45309'); return; }}
      var editEl = document.getElementById('topic-terms-' + id);
      var editTerms = (editEl && editEl.value || '').trim();
      if (!editTerms) {{ status('请至少保留一个关键词或别名', '#b45309'); return; }}
      issueTitle = '[topic-edit] ' + id;
      issueBody = 'terms: ' + editTerms;
    }} else {{
      if (!id) {{ status('缺少目标 ID', '#b45309'); return; }}
      issueTitle = '[' + action + '] ' + id;
      issueBody = '页面一键操作：' + action + ' ' + id;
    }}
    var pkey = action + '|' + (id || issueTitle);
    var saved = readPending();
    var issueNum = 0;
    var orig = {{action: action, text: btn.textContent, cls: btn.className}};
    busy = true;
    btn.disabled = true;
    var pendingMsg = {{'follow':'正在提交关注…','unfollow':'正在提交取消关注…','follow-topic':'正在提交关注专题…','unfollow-topic':'正在提交取消关注专题…','topic-add':'正在创建专题…','topic-suggest':'正在生成关键词建议…','topic-edit':'正在保存关键词…','topic-remove':'正在停用专题…','topic-restore':'正在恢复专题…','refresh':'正在提交事件更新…','update-event':'正在更新事件…','update-topic':'正在更新专题…','topic-analyze':'正在生成专题 AI 分析…','analyze-event':'正在生成事件 AI 分析…'}}[action] || '正在提交…';
    // 先给即时的关注状态反馈；若云端提交失败，catch 中回滚。
    if (action === 'follow-topic') {{
      btn.dataset.action = 'unfollow-topic'; btn.textContent = '取消关注专题'; btn.className = 'follow-btn ghost topic-follow-btn';
      status('已先显示关注，正在云端确认…');
    }} else if (action === 'unfollow-topic') {{
      btn.dataset.action = 'follow-topic'; btn.textContent = '关注专题'; btn.className = 'follow-btn topic-follow-btn';
      status('已先显示取消关注，正在云端确认…');
    }} else {{
      if (action === 'follow') btn.textContent = '已关注（处理中…）';
      else if (action === 'unfollow') btn.textContent = '已取消关注（处理中…）';
      else if (action === 'refresh') btn.textContent = '更新中…';
      else if (action === 'update-event') btn.textContent = '事件更新中…';
      else if (action === 'update-topic') btn.textContent = '专题更新中…';
      else if (action === 'topic-analyze' || action === 'analyze-event') btn.textContent = 'AI 分析中…';
      else if (action === 'topic-suggest') btn.textContent = '生成中…';
      else if (action === 'topic-edit') btn.textContent = '保存中…';
      else if (action === 'topic-remove') btn.textContent = '停用中…';
      else if (action === 'topic-restore') btn.textContent = '恢复中…';
      status(pendingMsg);
    }}
    try {{
      if (saved && saved.key === pkey && saved.num && (Date.now() - (saved.ts || 0)) < 600000) {{
        issueNum = saved.num;
        status('检测到同一操作正在处理，继续等待 issue #' + issueNum + '…');
      }} else {{
        var res = await fetchT('https://api.github.com/repos/' + REPO + '/issues', {{
          method: 'POST',
          headers: {{'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json'}},
          body: JSON.stringify({{title: issueTitle, body: issueBody}})
        }}, 20000);
        if (res.status === 401 || res.status === 403) throw new Error('Token 无效或权限不足（需要本仓库 Issues 写权限）');
        var data = await res.json();
        if (!res.ok) throw new Error(data.message || ('HTTP ' + res.status));
        issueNum = data.number;
        writePending({{key: pkey, num: issueNum, ts: Date.now()}});
        status('已提交（issue #' + issueNum + '），云端处理中…');
      }}
      var doneMsg = await waitIssue(issueNum, tok);
      writePending(null);
      if (action === 'topic-suggest') {{
        var mm = String(doneMsg || '').match(/关键词建议[：:]\\s*([\\s\\S]+)/);
        var suggested = mm ? mm[1].trim() : '';
        var outEl = document.getElementById('new-topic-terms');
        if (suggested && outEl) {{
          outEl.value = suggested;
          status('已生成关键词建议并填入文本框，可修改后点击“提交创建专题”', '#0f766e');
        }} else {{
          status(doneMsg || '未获取到关键词建议，请重试或手动填写', '#b45309');
        }}
        return;
      }}
      status(doneMsg + '；已完成，请刷新页面核对最新状态', '#0f766e');
      if (action === 'topic-analyze' || action === 'analyze-event') {{
        setTimeout(function(){{ location.reload(); }}, 1400);
      }}
      if (action === 'follow-topic') {{
        btn.dataset.action = 'unfollow-topic'; btn.textContent = '取消关注专题'; btn.className = 'follow-btn ghost topic-follow-btn';
      }} else if (action === 'unfollow-topic') {{
        btn.dataset.action = 'follow-topic'; btn.textContent = '重新关注专题'; btn.className = 'follow-btn topic-follow-btn';
      }} else {{
        btn.dataset.completed = '1';
        if (action === 'follow') btn.textContent = '已关注（刷新查看）';
        else if (action === 'unfollow') btn.textContent = '已取消关注（刷新查看）';
        else if (action === 'refresh') btn.textContent = '已更新（刷新查看）';
        else if (action === 'update-event') btn.textContent = '已更新（刷新查看）';
        else if (action === 'update-topic') btn.textContent = '已更新（刷新查看）';
        else if (action === 'topic-analyze' || action === 'analyze-event') btn.textContent = '分析已生成（刷新查看）';
        else if (action === 'topic-edit') btn.textContent = '已保存（刷新查看）';
        else if (action === 'topic-suggest') btn.textContent = '已生成';
        else if (action === 'topic-remove') btn.textContent = '已停用（刷新查看）';
        else if (action === 'topic-restore') btn.textContent = '已恢复（刷新查看）';
        else if (action === 'topic-add') btn.textContent = '已提交创建';
      }}
    }} catch(e) {{
      btn.dataset.action = orig.action; btn.textContent = orig.text; btn.className = orig.cls;
      if (String(e.message || '').indexOf('Token') >= 0) {{ try {{ localStorage.removeItem(KEY); }} catch(x) {{}} }}
      status('操作失败，已恢复原状态：' + (e.message || e), '#b45309');
    }} finally {{
      busy = false;
      if (document.body.contains(btn)) btn.disabled = false;
    }}
  }}
  document.querySelectorAll('[data-action]').forEach(function(b){{
    b.addEventListener('click', function(ev){{ ev.preventDefault(); runAction(b); }});
  }});
  var save = document.getElementById('gh-save');
  if (save) save.addEventListener('click', function(){{
    var t = (input.value || '').trim();
    if (!t) {{ msg.textContent = '请粘贴 GitHub Token'; return; }}
    setToken(t); modal.hidden = true;
    var btn = pending; pending = null;
    if (btn) runAction(btn);
  }});
  var cancel = document.getElementById('gh-cancel');
  if (cancel) cancel.addEventListener('click', function(){{ modal.hidden = true; pending = null; }});
  (function(){{
    var p = readPending();
    if (p && p.num && (Date.now() - (p.ts || 0)) < 600000) {{
      var a = String(p.key || '').split('|')[0];
      var names = {{'follow':'关注事件','unfollow':'取消关注事件','follow-topic':'关注专题','unfollow-topic':'取消关注专题','update-event':'更新事件','update-topic':'更新专题','topic-analyze':'专题 AI 分析','analyze-event':'事件 AI 分析','refresh':'更新事件','topic-add':'创建专题','topic-suggest':'生成关键词','topic-edit':'编辑关键词','topic-remove':'停用专题','topic-restore':'恢复专题'}};
      status('云端处理中：' + (names[a] || '关注操作') + '（issue #' + p.num + '）…完成后刷新查看', '#b45309');
    }}
  }})();
}})();
</script>"""


def _title_key(s) -> str:
    import re as _re
    return _re.sub(r"\W+", "", (s or "").lower())[:100]


def _dedupe_articles(articles):
    """显示层去重：同一标题或同一 URL 只保留一条（避免同一媒体多个 feed 重复）。"""
    out, seen_title, seen_url = [], set(), set()
    for a in articles or []:
        key = _title_key(a.get("title"))
        url = (a.get("url") or "").strip().lower()
        if (key and key in seen_title) or (url and url in seen_url):
            continue
        if key:
            seen_title.add(key)
        if url:
            seen_url.add(url)
        out.append(a)
    return out


def _pub_name(a, sources):
    src = sources.get(a.get("source_id"), {})
    return src.get("publisher") or a.get("source_id") or "?"


def _matrix_html(articles, sources):
    """媒体矩阵：单元格统计独立出版方；括号中为仅转载出版方。"""
    pubs = {}
    for a in articles:
        src = sources.get(a.get("source_id"), {})
        pub = src.get("publisher") or a.get("source_id")
        if not pub:
            continue
        info = pubs.setdefault(pub, {
            "country": src.get("country") or a.get("country") or "?",
            "mtype": src.get("mtype") or a.get("mtype") or "?",
            "only_repost": True,
        })
        if not a.get("is_repost"):
            info["only_repost"] = False
    if not pubs:
        return ""
    cells, rcells, rcount = Counter(), Counter(), Counter()
    for info in pubs.values():
        c, t = info["country"], info["mtype"]
        cells[(c, t)] += 1
        if info["only_repost"]:
            rcells[(c, t)] += 1
            rcount[c] += 1
    mcodes = sorted({c for c, _ in cells}, key=lambda c: -sum(v for (cc, _), v in cells.items() if cc == c))
    mtypes = sorted({t for _, t in cells})
    rows = []
    for c in mcodes:
        tds = []
        for t in mtypes:
            tot = cells.get((c, t), 0)
            rp = rcells.get((c, t), 0)
            if not tot:
                tds.append('<td class="n">–</td>')
            elif rp:
                tds.append(f'<td class="n">{tot}<span style="color:#94a3b8">（{rp}转）</span></td>')
            else:
                tds.append(f'<td class="n">{tot}</td>')
        rows.append(f"<tr><td>{esc(_country_zh(c))}</td>{''.join(tds)}"
                    f'<td class="n">{rcount.get(c, 0) or "–"}</td></tr>')
    return ('<div class="stats">单元格=独立出版方数；括号=其中仅转载；同一出版方多 feed 只计一次。</div>'
            '<div class="table-wrap"><table><tr><th>媒体所在区域</th>' + "".join(f"<th>{esc(t)}</th>" for t in mtypes)
            + "<th>仅转载合计</th></tr>" + "".join(rows) + "</table></div>")


def _timeline_groups(articles):
    ids = {a.get("id") for a in articles if a.get("id")}
    rep_counts = Counter()
    kept = []
    for a in sorted(articles, key=lambda x: x.get("published") or "", reverse=True):
        root = a.get("repost_root")
        if a.get("is_repost") and root and root in ids:
            rep_counts[root] += 1
            continue
        kept.append(a)
    return kept, rep_counts


def _logic_tree_html(target_type: str, target_id: str) -> str:
    """进展逻辑树：重要节点时间、摘要与可点击证据来源。"""
    try:
        from .common import db as _tree_db
        row = _tree_db().execute(
            "SELECT tree FROM analysis_trees WHERE target_type = ? AND target_id = ?",
            (target_type, target_id)).fetchone()
        nodes = json.loads(row["tree"] or "[]") if row else []
    except Exception:  # noqa: BLE001
        nodes = []
    if not isinstance(nodes, list) or not nodes:
        return ""
    items = []
    for n in nodes:
        if not isinstance(n, dict):
            continue
        ev_html = []
        for e in (n.get("evidence") or [])[:3]:
            label = f"{e.get('source') or '来源'} · {e.get('title') or ''}"[:100]
            if e.get("url"):
                ev_html.append(f'<a href="{esc(e.get("url"))}" target="_blank" rel="noopener">{esc(label)}</a>')
            else:
                ev_html.append(esc(label))
        items.append(
            f'<div class="lt-node"><div class="lt-date">{esc(n.get("date") or "未注明日期")}</div>'
            f'<div class="lt-title">{esc(n.get("title") or "")}</div>'
            f'<div class="lt-summary">{esc(n.get("summary") or "")}</div>'
            + (f'<div class="lt-ev">证据：{" / ".join(ev_html)}</div>' if ev_html else "")
            + '</div>')
    if not items:
        return ""
    return ('<section class="logic-tree"><h3>进展逻辑树</h3>'
            '<div class="lt">' + "".join(items) + '</div></section>')


def _event_ai_html(ev: dict) -> str:
    text = ""
    try:
        from .common import db as _ai_db
        row = _ai_db().execute("SELECT analysis FROM event_analyses WHERE event_id = ?",
                               (ev.get("id"),)).fetchone()
        if row and row["analysis"]:
            text = str(row["analysis"])
    except Exception:  # noqa: BLE001
        text = ""
    btn_label = "重新生成 AI 分析" if text else "获取 AI 分析"
    body = (f'<div class="ai-summary" style="margin:8px 0;padding:10px 12px;border-radius:8px;'
            f'background:#f0fdfa;border-left:3px solid #0f766e;line-height:1.75">{esc(text)}</div>'
            if text else '<div class="stats">尚未生成事件 AI 分析；点击按钮按当前报道生成简要分析。</div>')
    return ('<section id="event-ai" style="margin:14px 0">'
            '<h2>AI 分析</h2>'
            f'<button type="button" class="follow-btn" data-action="analyze-event" data-id="{esc(ev.get("id"))}">{btn_label}</button>'
            f'{body}</section>')


def render_event(ev: dict, members: list[dict], sources: dict, followed_id: int | None = None,
                 related: list | None = None, community_posts: list | None = None,
                 canceled: bool = False) -> str:
    occ = [c for c in (ev["countries"] or "").split(",") if c]
    media_codes = Counter(m["country"] for m in members if m["country"])
    mtypes = sorted({m["mtype"] for m in members})
    mcodes = [c for c, _ in media_codes.most_common()]

    # 矩阵：按独立出版方统计
    matrix = _matrix_html(members, sources)

    # 时间线（按发布时间升序，转载家族折叠）
    tl = []
    tl_kept, rep_counts = _timeline_groups(members)
    for m in tl_kept:
        dt = parse_dt(m["published"])
        when = to_local(dt) if dt else m["published"]
        extra = (f'<span class="chip">+{rep_counts[m["id"]]} 转载</span>'
                 if rep_counts.get(m.get("id")) else "")
        tl.append(f'<li><span class="when">{esc(when)}</span>'
                  f'<a href="{esc(m["url"])}" target="_blank" rel="noopener">{esc(m["title"])}</a>'
                  f'<span class="src">{esc(sources.get(m["source_id"], {}).get("name", m["source_id"]))}</span>'
                  f'{extra}{_zh_line(m.get("zh_title"))}</li>')

    reports = []
    for m in sorted(_dedupe_articles(members), key=lambda x: -x["weight"]):
        src = sources.get(m["source_id"], {})
        reports.append(f'<li><a href="{esc(m["url"])}" target="_blank" rel="noopener">{esc(m["title"])}</a>'
                       f'{_zh_line(m.get("zh_title"))}'
                       f'<div class="meta">{esc(src.get("name", m["source_id"]))} · {esc(src.get("city", ""))} · '
                       f'{esc(m["country"])} · {esc(m["mtype"])}'
                       f'{" · 转载" if m.get("is_repost") else ""}</div></li>')

    country_chips = "".join(f'<span class="chip c">{esc(_country_zh(c))}</span>' for c in occ)
    DOMAIN_ZH = {"politics": "时政", "tech": "科技", "society": "社会"}
    dom = DOMAIN_ZH.get(ev.get("domain") or "society", "社会")
    try:
        tags = json.loads(ev.get("tags") or "[]")
    except Exception:  # noqa: BLE001
        tags = []
    tag_html = "".join(f'<span class="chip">{esc(t)}</span>' for t in tags)
    follow_url = _github_issue_url(ev["id"], ev["title"])
    update_url = _github_action_url("update-event", ev["id"])
    update_html = (
        f' <button class="follow-btn ghost update-btn" data-action="update-event" data-id="{esc(ev["id"])}">事件更新</button>'
        + (f' <a class="follow-fallback" href="{esc(update_url)}" target="_blank" rel="noopener">'
           f'无需 Token：GitHub 提交</a>' if update_url else ""))
    if followed_id:
        unfollow_url = _github_unfollow_url(followed_id)
        follow_html = (
            f'<a class="follow-btn" href="follows/{followed_id}.html">已关注</a> '
            f'<button class="follow-btn ghost" data-action="unfollow" data-id="{followed_id}">取消关注</button>'
            + (f' <a class="follow-fallback" href="{esc(unfollow_url)}" target="_blank" rel="noopener">'
               f'无需 Token：GitHub 提交</a>' if unfollow_url else "")
            + f' <span class="follow-note">一键取消；历史内容保留</span>')
    elif canceled:
        follow_html = (
            '<span class="follow-cancelled">已取消</span> '
            f'<button class="follow-btn" data-action="follow" data-id="{esc(ev["id"])}">重新关注事件</button>'
            + (f' <a class="follow-fallback" href="{esc(follow_url)}" target="_blank" rel="noopener">'
               f'无需 Token：GitHub 提交</a>' if follow_url else ""))
    else:
        follow_html = (
            f'<button class="follow-btn" data-action="follow" data-id="{esc(ev["id"])}">关注事件</button>'
            + (f' <a class="follow-fallback" href="{esc(follow_url)}" target="_blank" rel="noopener">'
               f'无需 Token：GitHub 提交</a>' if follow_url else ""))
    follow_html += update_html
    net_html = ""
    if related:
        net_items = []
        for rel in related:
            rel_id = rel.get("id")
            if not rel_id:
                continue
            fid = rel.get("followed_id")
            if fid:
                action = f'<a class="follow-fallback" href="../follows/{fid}.html">已关注</a>'
            else:
                action = (f'<button class="follow-btn" style="padding:2px 10px;font-size:12px" '
                          f'data-action="follow" data-id="{esc(rel_id)}">关注此线</button>')
            shared = "、".join(rel.get("shared") or [])
            meta = f'{rel.get("n_sources", 0)} 家 · {esc((rel.get("first_ts") or "")[:16].replace("T", " "))}'
            if shared:
                meta += f' · 共同实体 {esc(shared)}'
            net_items.append(
                f'<li><a href="events/{esc(rel_id)}.html">{esc(rel.get("title"), 130)}</a>'
                f'{_zh_line(rel.get("title_zh"))} {action}<div class="meta">{meta}</div></li>')
        if net_items:
            net_html = ('<h2 id="related">相关事件网络（可单独追踪事件线）</h2>'
                        '<div class="stats">按共同实体或标题相似度关联；点击事件查看其时间线，或点“关注此线”单独追踪。</div>'
                        f'<ul class="reports">{"".join(net_items)}</ul>')
    comm_html = ""
    if community_posts:
        c_items = []
        for c in community_posts:
            url = c.get("url") or f"https://news.ycombinator.com/item?id={c.get('id')}"
            when = _fmt_local(c.get("created"))
            c_items.append(
                f'<li><a href="{esc(url)}" target="_blank" rel="noopener">{esc(c.get("title"), 140)}</a>'
                f'<div class="meta">{int(c.get("points") or 0)} 分 · {int(c.get("comments") or 0)} 条讨论 · '
                f'{esc(when)} · {esc(c.get("source") or "Hacker News")}</div></li>')
        comm_html = ('<h2 id="community">社区讨论（Hacker News / Lobsters · 英文样本，非事实层）</h2>'
                     '<div class="stats">仅展示与事件标题匹配的 HN 帖子；样本有限，不代表全球舆论。</div>'
                     f'<ul class="reports">{"".join(c_items)}</ul>')
    return (_head(ev["title"],
                  canonical=f"https://zuoleijiang.github.io/news/a/events/{ev['id']}.html",
                  description=f"事件观察台事件页：{ev['title']}，包含多源报道矩阵、时间线、地点与社区讨论。") +
            f'<a class="back" href="../index.html">← 返回热点榜</a> · <a class="back" href="../archive/index.html">事件观察台归档</a>'
            f'<div class="stats">{follow_html}</div>'
            f'<div id="action-status" class="stats" style="color:#0f766e"></div>'
            '<div class="nav-row"><span class="nav-label">事件栏目</span><div class="sec-tabs" id="event-tabs"></div></div>'
            f'<header id="overview"><h1>{esc(ev["title"])}</h1>{_zh_line(ev.get("title_zh"), "zh-title")}'
            f'<div class="sub">{ev["n_articles"]} 篇报道 · {ev["n_sources"]} 个独立来源 · 转载 {ev.get("n_reposts", 0)} 篇 · 热度 {ev["heat"]:.2f} · {esc(dom)}</div>'
            f'<div class="stats">发生地：{country_chips or "未识别"} {tag_html}</div></header>'
            + _event_ai_html(ev) + _logic_tree_html("event", ev["id"])
            + _local_map_html(occ[:1], mcodes, occ_links={c: f'{ev["id"]}.html' for c in occ[:1]})
            + f'<h2 id="matrix">媒体报道矩阵</h2>{matrix or "<div class=empty>无</div>"}'
            f'<h2 id="timeline">时间线（北京时间 · 新→旧）</h2><ul class="tl">{"".join(tl)}</ul>'
            + comm_html + net_html +
            f'<details id="reports" style="margin-top:18px"><summary>全部报道（{len(reports)} 篇）</summary>'
            f'<ul class="reports">{"".join(reports)}</ul></details>'
            f'<div class="stats"><a href="#overview">↑ 返回顶部</a></div>'
            f'<footer>项目 A · 事件观察台（P0）· 自动聚类结果，可能有误；数据以原文为准。</footer>'
            + _event_tabs_script() + _action_ui_script() + '</body></html>')


DOMAIN_LABELS = [("politics", "时政"), ("tech", "科技"), ("society", "社会")]


def _chips(ev):
    return "".join(f'<span class="chip c">{esc(_country_zh(c))}</span>'
                   for c in (ev.get("countries") or "").split(",") if c)


def _tag_chips(ev):
    try:
        tags = json.loads(ev.get("tags") or "[]")
    except Exception:  # noqa: BLE001
        tags = []
    return "".join(f'<span class="chip">{esc(t)}</span>' for t in tags)


def _source_name(source_id, sources: dict | None) -> str:
    if not source_id:
        return "未知来源"
    src = (sources or {}).get(source_id, {}) or {}
    return str(src.get("name") or src.get("publisher") or source_id)


def _format_source_names(names: list[str], limit: int = 3) -> str:
    if not names:
        return ""
    if len(names) > limit:
        return "、".join(names[:limit]) + f" 等 {len(names)} 家"
    return "、".join(names)


def _event_source_summary(ev: dict, sources: dict | None, limit: int = 3) -> str:
    names = []
    for m in ev.get("members") or []:
        name = _source_name(m.get("source_id"), sources)
        import re as _re
        name = _re.sub(r"\s*[（(]Google News 聚合[)）]\s*", "", name)
        if name not in names:
            names.append(name)
    return _format_source_names(names, limit)


def _follow_source_summary(fid, sources: dict | None, limit: int = 3) -> str:
    try:
        from .common import db
        rows = db().execute(
            """SELECT DISTINCT a.source_id FROM followed_articles fa
               JOIN articles a ON a.id = fa.article_id WHERE fa.follow_id = ?""",
            (fid,)).fetchall()
    except Exception:  # noqa: BLE001
        return ""
    names = []
    for r in rows:
        name = _source_name(r["source_id"], sources)
        if name not in names:
            names.append(name)
    return _format_source_names(names, limit)


def _tabs_group_script(bar_id: str, defs: list, pane_class: str, btn_class: str) -> str:
    """把平铺的页面区块按给定锚点分组成标签页，仅显示当前页。"""
    import json as _json
    return f"""<script>(function(){{
var defs={_json.dumps(defs, ensure_ascii=False)};
var bar=document.getElementById({_json.dumps(bar_id)});
var anchors=defs.map(function(d){{return document.getElementById(d[0]);}}).filter(Boolean);
if(!bar||!anchors.length)return;
var panes=[];
anchors.forEach(function(a,idx){{
  var d=defs.filter(function(x){{return x[0]===a.id;}})[0]||[a.id,a.id];
  var pane=document.createElement('section');
  pane.className='{pane_class}'; pane.setAttribute('data-pane',a.id);
  a.parentNode.insertBefore(pane,a);
  var cur=a;
  while(cur){{
    var nxt=cur.nextSibling;
    if(nxt&&nxt.nodeType===1&&(anchors.indexOf(nxt)>=0||nxt.tagName==='FOOTER'||nxt.classList.contains('sec-tabs')))break;
    pane.appendChild(cur); cur=nxt;
  }}
  var b=document.createElement('button'); b.type='button'; b.className='{btn_class}'; b.textContent=d[1];
  b.addEventListener('click',function(){{
    panes.forEach(function(p){{p.classList.remove('active');}});
    bar.querySelectorAll('.'+'{btn_class}').forEach(function(x){{x.classList.remove('active');}});
    pane.classList.add('active'); b.classList.add('active');
  }});
  bar.appendChild(b); panes.push(pane);
}});
panes[0].classList.add('active'); bar.querySelector('.'+'{btn_class}').classList.add('active');
}})();</script>"""


def _event_tabs_script() -> str:
    body = _tabs_group_script("event-tabs",
        [["matrix","媒体矩阵"],["timeline","时间线"],
         ["community","社区"],["related","相关事件"],["reports","全部报道"]],
        "ev-pane", "sec-tab")
    pager = """<script>(function(){
var pane=document.querySelector('.ev-pane[data-pane="reports"]');
if(!pane)return; var ul=pane.querySelector('ul.reports'); if(!ul)return;
var items=Array.prototype.slice.call(ul.children); if(items.length<=10)return;
var per=10, page=1;
var bar=document.createElement('div'); bar.className='pager';
var prev=document.createElement('button'); prev.textContent='上一页';
var next=document.createElement('button'); next.textContent='下一页';
var info=document.createElement('span'); bar.appendChild(prev);bar.appendChild(info);bar.appendChild(next);
ul.parentNode.insertBefore(bar,ul.nextSibling);
function render(){items.forEach(function(it,i){it.style.display=(i>=(page-1)*per&&i<page*per)?'':'none';});
var pages=Math.max(1,Math.ceil(items.length/per)); info.textContent='第 '+page+' / '+pages+' 页';
prev.disabled=page<=1; next.disabled=page>=pages;}
prev.onclick=function(){if(page>1){page--;render();}};
next.onclick=function(){if(page<Math.ceil(items.length/per)){page++;render();}};
render();})();</script>"""
    return body + pager


def _home_tabs_script() -> str:
    return _tabs_group_script("home-tabs",
        [["top-hot","热点速览"],["map","地图"],["follows","关注"],["topics","专题"],
         ["auto-topics","自动发现"],["official","官方发布"],["regions","区域头条"],
         ["health","来源健康"],["hot-tabs","领域/社区"]],
        "sec-pane", "sec-tab")


def _map_toggle_script() -> str:
    return ("<script>(function(){document.querySelectorAll('input[data-layer-toggle]').forEach(function(cb){"
            "function sync(){var layer=cb.getAttribute('data-layer-toggle');"
            "document.querySelectorAll('[data-layer=\"'+layer+'\"]').forEach(function(el){el.style.display=cb.checked?'':'none';});}"
            "cb.addEventListener('change',sync);sync();});})();</script>")


def _all_map_events() -> list[dict]:
    """当前全部事件（用于非事件页顶部的全事件地图）。"""
    try:
        from .common import db
        rows = db().execute(
            "SELECT id,title,n_sources,heat,countries,domain FROM events ORDER BY heat DESC").fetchall()
        return [dict(r) for r in rows]
    except Exception:  # noqa: BLE001
        return []


def _hot_map_svg(events: list[dict], base: str = "world.svg", events_prefix: str = "events/",
                 heading: str = "全球事件地图") -> str:
    """全事件地图：按发生地聚合全部事件，点击圆点或区域列表查看事件。"""
    by_country = {}
    for ev in events:
        # 每个事件只按“主要发生国”计入一个地区，避免同一事件因多个国家提及而重复计数
        codes = [x.strip() for x in (ev.get("countries") or "").split(",") if x.strip()]
        if not codes:
            continue
        c = codes[0]
        if c not in COUNTRIES:
            continue
        by_country.setdefault(c, []).append({
            "id": ev["id"], "title": ev.get("title") or "",
            "n_sources": ev.get("n_sources", 0), "heat": round(float(ev.get("heat") or 0), 2),
        })
    W, H = 660, 340

    def xy(code):
        v = COUNTRIES.get(code)
        if not v:
            return None
        lat, lon = v[2], v[3]
        return (lon + 180) / 360 * W, (90 - lat) / 180 * H

    total = len(events)
    covered = len(by_country)
    parts = [f'<svg class="map" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="全球事件发生地地图" style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px">',
             f'<image href="{base}" x="0" y="0" width="{W}" height="{H}" preserveAspectRatio="none"/>']
    maxc = max((len(v) for v in by_country.values()), default=1)
    label_codes = {code for code, _ in sorted(by_country.items(), key=lambda kv: -len(kv[1]))[:6]}
    for code, evs in sorted(by_country.items(), key=lambda kv: -len(kv[1])):
        p = xy(code)
        if not p:
            continue
        n = len(evs)
        r = 3.0 + 9.0 * ((n / maxc) ** 0.5)  # 半径按事件数量单调递增
        zh = _country_zh(code)
        lx = p[0] + r + 4 if p[0] <= W * 0.72 else p[0] - r - 4
        anchor = "start" if p[0] <= W * 0.72 else "end"
        label_cls = "hot-label" if code in label_codes else "hot-label secondary"
        label = (f'<text class="{label_cls}" data-layer="hot" x="{lx:.1f}" y="{p[1] + 3.5:.1f}" '
                 f'text-anchor="{anchor}">{esc(zh)} {n}</text>')
        parts.append(
            f'<g class="hot-country" data-country="{esc(code)}" tabindex="0" role="button" aria-pressed="false" '
            f'aria-label="{esc(zh)}，{n} 个事件，点击查看事件列表">'
            f'<circle class="hot-marker" data-layer="hot" cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{r:.1f}" '
            f'fill="#f97316" fill-opacity="0.86" stroke="#fff" stroke-width="1">'
            f'<title>{esc(zh)} · {n} 个事件（点击查看事件）</title></circle>{label}</g>')
    parts.append("</svg>")

    data = {}
    for code, evs in by_country.items():
        top_events = sorted(evs, key=lambda e: ((e.get("n_sources") or 0) >= 2, e.get("heat") or 0),
                            reverse=True)[:30]
        data[code] = {"name": _country_zh(code), "total": len(evs), "events": top_events}
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    buttons = "".join(
        f'<button type="button" class="region-btn" data-country="{esc(code)}" aria-pressed="false">{esc(_country_zh(code))} {len(evs)}</button>'
        for code, evs in sorted(by_country.items(), key=lambda kv: -len(kv[1])))
    out = (
        f'<section class="global-map" id="map" data-events-prefix="{esc(events_prefix)}">'
        f'<div class="map-head"><h2>{esc(heading)}</h2>'
        f'<div class="stats">共 {total} 个事件 · 按主要发生地统计（每个事件只计一次）· 覆盖 {covered} 个国家/地区 · 圆点越大事件越多；默认标注前 6，悬停或选中显示地区名</div></div>'
        '<div class="map-tools">'
        '<label><input type="checkbox" checked data-layer-toggle="hot"> 显示事件发生地</label>'
        '<span>圆点越大表示事件越多；点击圆点或右侧地区按钮，圆点和列表会联动高亮（不刷新页面）</span></div>'
        '<div class="map-layout"><div>' + "".join(parts) + '</div>'
        '<aside class="map-side">'
        '<div class="map-side-head"><div class="side-title">区域事件列表 <span class="side-hint">核心视图</span></div>'
        '<div class="side-desc">选择地区或点击地图圆点，查看该地区热点事件；点击标题进入事件页追踪。</div></div>'
        f'<div class="region-btns">{buttons}</div>'
        '<div id="map-event-panel" class="map-panel"><div class="stats">点击地图圆点或区域按钮查看事件列表。</div></div>'
        '</aside></div>'
        f'<script type="application/json" id="map-events-data" data-events-prefix="{esc(events_prefix)}">{payload}</script>'
        '<script>(function(){var meta=document.getElementById("map-events-data");var data={};'
        'try{data=JSON.parse(meta.textContent||"{}");}catch(e){}'
        'var prefix=(meta&&meta.getAttribute("data-events-prefix"))||"events/";'
        'var path=location.pathname.replace(/\\\\/g,"/");'
        'if(/\\/(topics|follows|archive)\\/[^/]+$/.test(path))prefix="../events/";'
        'var panel=document.getElementById("map-event-panel");'
        'function show(code){var item=data[code];if(!panel||!item)return;'
        'panel.innerHTML="";var h=document.createElement("div");h.className="map-panel-title";'
        'h.textContent=item.name+" · "+item.total+" 个事件";panel.appendChild(h);'
        'var sub=document.createElement("div");sub.className="map-panel-sub";sub.textContent=item.total>item.events.length?("按热度显示前 "+item.events.length+" 条"):"按事件热度排序";panel.appendChild(sub);'
        'if(!item.events.length){var e=document.createElement("div");e.className="stats";e.textContent="暂无事件";panel.appendChild(e);}'
        'item.events.forEach(function(ev,idx){var wrap=document.createElement("div");wrap.className="region-event-row";'
        'var tl=document.createElement("div");tl.className="region-event-title";var num=document.createElement("span");num.className="region-event-rank";num.textContent=(idx+1);tl.appendChild(num);'
        'var a=document.createElement("a");a.className="ev-link";a.href=prefix+ev.id+".html";a.textContent=ev.title;tl.appendChild(a);wrap.appendChild(tl);'
        'if(!/[\u4e00-\u9fff]/.test(ev.title||"")){'
        'var z=window.EWTr&&window.EWTr.cached(ev.title);'
        'var row=document.createElement("div");row.className="gtr-row compact-gtr";'
        'var box=document.createElement("div");box.className="gtr";box.setAttribute("data-source-title",ev.title);box.textContent=z?("中文："+z):"";'
        'var tb=document.createElement("button");tb.type="button";tb.className="tr-btn gtr-btn";tb.setAttribute("data-global-translate","");tb.title="点击翻译";tb.textContent="翻译";'
        'row.appendChild(box);row.appendChild(tb);wrap.appendChild(row);}'
        'var m=document.createElement("div");m.className="region-event-meta";m.textContent="出版方 "+ev.n_sources+" · 热度 "+ev.heat;wrap.appendChild(m);panel.appendChild(wrap);});'
        'document.querySelectorAll(".region-btn").forEach(function(b){var on=b.getAttribute("data-country")===code;b.classList.toggle("active",on);b.setAttribute("aria-pressed",on?"true":"false");});'
        'document.querySelectorAll(".hot-country").forEach(function(g){var on=g.getAttribute("data-country")===code;g.classList.toggle("selected",on);g.setAttribute("aria-pressed",on?"true":"false");});}'
        'document.querySelectorAll(".hot-country").forEach(function(g){g.addEventListener("click",function(){show(g.getAttribute("data-country"));});'
        'g.addEventListener("keydown",function(e){if(e.key==="Enter"||e.key===" "){e.preventDefault();show(g.getAttribute("data-country"));}});});'
        'document.querySelectorAll(".region-btn").forEach(function(b){b.addEventListener("click",function(){show(b.getAttribute("data-country"));});});'
        'var firstBtn=document.querySelector(".region-btn");if(firstBtn)show(firstBtn.getAttribute("data-country"));'
        '})();</script>'
        '<script>(function(){document.querySelectorAll("input[data-layer-toggle]").forEach(function(cb){'
        'function sync(){var layer=cb.getAttribute("data-layer-toggle");document.querySelectorAll(\'[data-layer="\'+layer+\'"]\').forEach(function(el){el.style.display=cb.checked?"":"none";});}'
        'cb.addEventListener("change",sync);sync();});})();</script>'
        '</section>'
    )
    return out


def render_index(events: list[dict], community: list[dict], meta: dict, follows: list | None = None,
                 topics: list | None = None, regions: list | None = None,
                 official: list | None = None, health: dict | None = None,
                 domains: dict | None = None, sources: dict | None = None) -> str:
    follows = follows or []
    topics = topics or []
    regions = regions or []
    official = official or []
    domains = domains or {}
    sources = sources or {}
    dlabel = dict(DOMAIN_LABELS)
    parts = [
        _head("事件观察台", "page-wide home-page",
              canonical="https://zuoleijiang.github.io/news/a/index.html"),
        f'<header><h1>事件观察台</h1><div class="sub">全球时政 · 科技 · 社会 —— 生成于 {now_cn().strftime("%Y-%m-%d %H:%M")}（北京时间）</div>'
        f'<div class="stats">文章 {meta.get("articles", 0)} · 事件 {meta.get("events", 0)} · 来源 {meta.get("sources", 0)} · 社区 {meta.get("community", 0)}</div></header>',
        '<div id="action-status" class="stats" style="color:#0f766e"></div>',
        '<div class="nav-row"><span class="nav-label">跨项目入口</span><nav class="topnav" aria-label="跨项目入口">'
        '<a href="../b/weekly.html">科研周报</a>'
        '<a href="../b/index.html">学术日报入口</a><a href="archive/index.html">事件观察台归档</a></nav></div>',
        # 非事件页最上方：全事件地图
        _hot_map_svg(_all_map_events(), base="world.svg", events_prefix="events/",
                     heading="全球事件地图"),
    ]

    # 左栏：媒体热点 + 社区热点
    # 媒体/社区热点与全球头条共用同一套中文翻译行 + 点击翻译兜底
    def _has_cjk(text: str) -> bool:
        return any("\u4e00" <= ch <= "\u9fff" for ch in (text or ""))

    def _gtr_html(zh: str, title: str) -> str:
        if _has_cjk(title):
            return ""
        label = f'中文：{esc(zh)}' if zh else ''
        return (
            f'<div class="gtr-row compact-gtr"><div class="gtr" data-source-title="{esc(title)}">{label}</div>'
            f'<button type="button" class="tr-btn gtr-btn" data-global-translate title="点击翻译">翻译</button></div>')

    top_hot = sorted([e for e in events if (e.get("n_sources") or 0) >= 2],
                     key=lambda e: e.get("heat") or 0, reverse=True)[:6]
    top_hot_ids = {e.get("id") for e in top_hot}
    media_rows = []
    if top_hot:
        for i, ev in enumerate(top_hot, 1):
            src_sum = _event_source_summary(ev, sources, limit=2)
            src_line = f'来源：{esc(src_sum)} · ' if src_sum else ""
            ev_title = ev.get("title") or ""
            ev_zh = ev.get("title_zh") or ev.get("zh_title") or ev.get("zh_t") or ""
            media_rows.append(
                f'<div class="ev" data-tr-skip="1"><div><span class="rank">{i}</span>'
                f'<a class="t" href="events/{esc(ev["id"])}.html">{esc(ev_title, 150)}</a></div>'
                f'{_gtr_html(ev_zh, ev_title)}'
                f'<div class="m">{src_line}{esc(dlabel.get(ev.get("domain") or "society", ev.get("domain") or ""))} · '
                f'出版方 {ev.get("n_sources", 0)} · 报道 {ev.get("n_articles", 0)} · '
                f'媒体热度 {float(ev.get("heat") or 0):.2f}</div></div>')
    else:
        media_rows.append('<div class="empty">暂无多源事件。</div>')
    media_panel = (
        '<section class="home-col panel dash-panel hot-panel media-hot-panel" id="hot-media">'
        '<h2><span class="hot-badge media">媒体</span>媒体热点</h2>'
        '<div class="hot-desc">按媒体覆盖数、出版方数量与报道热度排序；看的是媒体报道广度。</div>'
        '<div class="hot-list">' + "".join(media_rows) + '</div></section>')
    comm_evs = sorted([e for e in events if (e.get("community_heat") or 0) > 0 and e.get("id") not in top_hot_ids],
                      key=lambda e: e.get("community_heat") or 0, reverse=True)[:6]
    comm_rows = []
    if comm_evs:
        for i, ev in enumerate(comm_evs, 1):
            src_sum = _event_source_summary(ev, sources, limit=2)
            src_line = f'来源：{esc(src_sum)} · ' if src_sum else ""
            ev_title = ev.get("title") or ""
            ev_zh = ev.get("title_zh") or ev.get("zh_title") or ev.get("zh_t") or ""
            try:
                c_items = json.loads(ev.get("community_items") or "[]")
            except Exception:  # noqa: BLE001
                c_items = []
            c_detail = ""
            if c_items:
                rid = f"comm-src-{ev.get('id')}"
                rows = "".join(
                    f'<a class="ev-link" href="{esc(it.get("url") or "")}" target="_blank" rel="noopener">{esc(it.get("title") or "", 140)}</a>'
                    f'<div class="stats">{esc(it.get("source") or it.get("source_id") or "社区")} · 原始分数 {it.get("points", 0)} · 评论 {it.get("comments", 0)} · 归一化讨论分 {float(it.get("score") or 0):.0f}</div>'
                    for it in c_items[:12] if it.get("url"))
                c_detail = (f' <button type="button" class="region-more-btn" data-region-more="{rid}" data-modal-title="社区来源详情">来源详情 {len(c_items)}</button>'
                            f'<div class="region-more-data" id="{rid}" hidden>{rows}</div>')
            badge_names = {"hn": "HN", "lobsters": "Lobsters", "reddit": "Reddit", "mastodon": "Mastodon",
                           "lemmy": "Lemmy", "v2ex": "V2EX", "bluesky": "Bluesky", "devto": "dev.to"}
            badge_items = [x.strip() for x in (ev.get("community_sources") or "").split(",") if x.strip()]
            badge_html = "".join(f' <span class="src-tag">{esc(badge_names.get(x.lower(), x))}</span>' for x in badge_items[:4])
            if len(badge_items) > 4:
                badge_html += f' <span class="src-tag">+{len(badge_items)-4}</span>'
            comm_rows.append(
                f'<div class="ev" data-tr-skip="1"><div><span class="rank">{i}</span>'
                f'<a class="t" href="events/{esc(ev["id"])}.html">{esc(ev_title, 150)}</a></div>'
                f'{_gtr_html(ev_zh, ev_title)}'
                f'<div class="m">{src_line}讨论分 {float(ev.get("community_heat") or 0):.0f} · '
                f'出版方 {ev.get("n_sources", 0)} · 报道 {ev.get("n_articles", 0)}'
                + badge_html + c_detail + '</div></div>')
    elif community:
        for i, c in enumerate(sorted(community, key=lambda x: (x.get("points") or 0) + 2 * (x.get("comments") or 0),
                                     reverse=True)[:6], 1):
            url = c.get("url") or f"https://news.ycombinator.com/item?id={c.get('id')}"
            c_title = c.get("title") or ""
            comm_rows.append(
                f'<div class="ev" data-tr-skip="1"><div><span class="rank">{i}</span>'
                f'<a class="t" href="{esc(url)}" target="_blank" rel="noopener">{esc(c_title, 140)}</a></div>'
                f'{_gtr_html("", c_title)}'
                f'<div class="m">{c.get("points") or 0} 分 · {c.get("comments") or 0} 条讨论 · '
                f'{esc(c.get("source") or "Hacker News")}</div></div>')
    else:
        comm_rows.append('<div class="empty">暂无社区热点。</div>')
    community_panel = (
        '<section class="home-col panel dash-panel hot-panel community-hot-panel" id="hot-community">'
        '<h2><span class="hot-badge community">社区</span>社区热点</h2>'
        '<div class="hot-desc">按 HN / Lobsters / Mastodon / Lemmy / V2EX 的归一化讨论分排序；仅代表社区讨论，不等于事实。</div>'
        '<div class="hot-list">' + "".join(comm_rows) + '</div></section>')

    # 右栏：全球头条（按区域分小项展示；每条标媒体来源，外文标题自动附中文翻译）

    def _global_item_html(it: dict) -> str:
        agg = '<span class="chip">聚合</span>' if it.get("aggregate") else ""
        non_cn = not _has_cjk(it.get("title") or "")
        skip = ' data-tr-skip="1"' if non_cn else ""
        return (
            f'<div class="global-item"{skip}><div class="gt"><a href="{esc(it.get("url"))}" target="_blank" rel="noopener">'
            f'{esc(it.get("title"), 160)}</a></div>'
            f'<div class="gm"><span class="src-name">{esc(it.get("source") or "未知来源")}</span> {agg} · '
            f'{esc(_fmt_local(it.get("published")))} 北京时间</div>'
            f'{_gtr_html(it.get("zh_t") or "", it.get("title") or "")}</div>')

    def _global_event_item_html(ev: dict) -> str:
        title = ev.get("title") or ""
        zh = ev.get("title_zh") or ev.get("zh_title") or ev.get("zh_t") or ""
        return (f'<div class="global-item event-hot" data-tr-skip="1">'
                f'<div class="gt"><a href="events/{esc(ev.get("id"))}.html">{esc(title, 160)}</a></div>'
                f'{_gtr_html(zh, title)}'
                f'<div class="gm">当地 · 出版方 {ev.get("n_sources", 0)} · '
                f'报道 {ev.get("n_articles", 0)} · 热度 {float(ev.get("heat") or 0):.2f}</div></div>')

    global_groups = []
    off_items, seen_off = [], set()
    for it in official:
        key = (it.get("title") or "").strip().lower()
        if not key or key in seen_off:
            continue
        seen_off.add(key)
        off_items.append({
            "title": it.get("title") or "", "url": it.get("url") or "",
            "source": it.get("source_name") or "", "published": it.get("published") or "",
            "zh_t": it.get("zh_t") or it.get("zh_title") or "", "aggregate": bool(it.get("aggregate")),
        })
    off_items.sort(key=lambda x: x.get("published") or "", reverse=True)
    if off_items or events:
        cn_hot = []
        for ev in events:
            codes = [c.strip() for c in (ev.get("countries") or "").split(",") if c.strip()]
            if codes and codes[0] == "CN":
                cn_hot.append(ev)
        cn_hot.sort(key=lambda e: (float(e.get("heat") or 0) + 0.05 * float(e.get("community_heat") or 0)), reverse=True)
        cn_hot = cn_hot[:4]
        global_groups.append({
            "name": "中国官方发布", "items": off_items, "visible": 5,
            "events": cn_hot, "visible_events": 6,
            "media_count": len(off_items), "event_count": len(cn_hot),
            "n_sources": len({x.get("source") for x in off_items if x.get("source")}),
            "n_langs": 1, "official": True,
        })
    for rg in regions:
        items, seen_rg = [], set()
        src_seen = Counter()
        for it in rg.get("items") or []:
            key = (it.get("title") or "").strip().lower()
            if not key or key in seen_rg:
                continue
            src = it.get("source_name") or it.get("source_id") or "未知来源"
            pub = it.get("publisher") or it.get("source_id") or src
            if src_seen[pub] >= 1:  # 同一出版方（含多语言子站）每个地区最多 1 条
                continue
            src_seen[pub] += 1
            seen_rg.add(key)
            items.append({
                "title": it.get("title") or "", "url": it.get("url") or "",
                "source": src, "published": it.get("published") or "",
                "zh_t": it.get("zh_title") or "", "aggregate": False,
            })
        items.sort(key=lambda x: x.get("published") or "", reverse=True)
        rcodes = {str(c).strip() for c in (rg.get("countries") or []) if str(c).strip()}
        hot_events = []
        for ev in events:
            codes = [c.strip() for c in (ev.get("countries") or "").split(",") if c.strip()]
            if codes and codes[0] in rcodes:
                hot_events.append(ev)
        def _ev_w(e):
            return float(e.get("heat") or 0) + 0.05 * float(e.get("community_heat") or 0)
        hot_events.sort(key=_ev_w, reverse=True)
        # 地区热点事件按主要发生国轮流取，避免俄罗斯等单一国家占满整个地区卡片
        by_cty = defaultdict(list)
        for ev in hot_events:
            code = (ev.get("countries") or "").split(",")[0].strip()
            by_cty[code].append(ev)
        cty_order = sorted(by_cty, key=lambda c: _ev_w(by_cty[c][0]), reverse=True)
        balanced = []
        while len(balanced) < 6 and any(by_cty[c] for c in cty_order):
            for c in cty_order:
                if by_cty[c] and len(balanced) < 6:
                    balanced.append(by_cty[c].pop(0))
        hot_events = balanced
        if items or hot_events:
            global_groups.append({
                "name": rg.get("name") or "其他", "items": items, "visible": 6,
                "events": hot_events, "visible_events": 6,
                "n_sources": rg.get("n_sources", 0), "n_langs": rg.get("n_langs", 0),
                "media_count": len(items), "event_count": len(hot_events),
                "official": False,
            })
    official_groups = [g for g in global_groups if g.get("official")]
    other_groups = [g for g in global_groups if not g.get("official")]
    other_groups.sort(key=lambda g: max((x.get("published") or "" for x in g["items"]), default=""),
                      reverse=True)
    global_groups = official_groups + other_groups

    global_head = ['<div class="dash-global-head" id="global-headlines">',
                   '<div class="dash-global-title"><h2>全球头条</h2>'
                   '<div class="stats">按区域切换：左侧是当地媒体头条，右侧是当地正在发生；外文标题附中文翻译。</div></div>']
    pair_parts = []
    if global_groups:
        default_gi = next((i for i, g in enumerate(global_groups) if not g.get("official")), 0)
        global_head.append('<div class="region-tabs" role="tablist" aria-label="全球头条区域">')
        for gi, g in enumerate(global_groups):
            active = " active" if gi == default_gi else ""
            global_head.append(f'<button type="button" class="region-tab{active}" data-region-tab="{gi}" '
                               f'role="tab" aria-selected="{"true" if gi == default_gi else "false"}">{esc(g["name"])}</button>')
        global_head.append('</div></div>')
        pair_parts.append('<div class="global-pairs">')
        for gi, g in enumerate(global_groups):
            hidden_attr = "" if gi == default_gi else " hidden"
            evs_g = g.get("events") or []
            pair_parts.append(f'<div class="global-pair" data-region-panel="{gi}" role="tabpanel"{hidden_attr}>')
            # 左：当地媒体头条（绿色）
            pair_parts.append('<section class="home-col panel dash-panel global-panel media-panel">')
            left_title = '官方发布' if g.get("official") else '当地媒体头条'
            left_badge = '官方' if g.get("official") else '媒体'
            pair_parts.append(f'<h2><span class="hot-badge media">{left_badge}</span>{left_title}</h2>')
            pair_parts.append(f'<div class="panel-meta"><span class="region-badge">{esc(g["name"])}</span>'
                              f'<span class="region-meta">媒体 {len(g["items"])} 条 · {g.get("n_sources", 0)} 个来源</span></div>')
            pair_parts.append('<div class="global-list">')
            visible_n = min(6, g.get("visible", 6))
            for it in g["items"][:visible_n]:
                pair_parts.append(_global_item_html(it))
            pair_parts.append('</div>')
            if len(g["items"]) > visible_n:
                rid = f"region-more-{gi}-media"
                pair_parts.append(f'<button type="button" class="region-more-btn" data-region-more="{rid}" '
                                  f'data-modal-title="{esc(g["name"])} · 媒体头条">全部 {len(g["items"])} 条头条</button>')
                pair_parts.append(f'<div class="region-more-data" id="{rid}" hidden>'
                                  + "".join(_global_item_html(it) for it in g["items"]) + '</div>')
            pair_parts.append('</section>')
            # 右：当地正在发生（与社区热点同色）
            pair_parts.append('<section class="home-col panel dash-panel global-panel events-panel">')
            pair_parts.append('<h2><span class="hot-badge community">事件</span>当地正在发生</h2>')
            ev_meta = f'当地事件 {len(evs_g)} 个' if g.get("official") else f'当地事件 {len(evs_g)} 个 · 按发生地筛选'
            pair_parts.append(f'<div class="panel-meta"><span class="region-badge event-region-badge">{esc(g["name"])}</span>'
                              f'<span class="region-meta">{esc(ev_meta)}</span></div>')
            pair_parts.append('<div class="global-list local-events-list">')
            if evs_g:
                visible_ev = min(6, g.get("visible_events", 6))
                for ev in evs_g[:visible_ev]:
                    pair_parts.append(_global_event_item_html(ev))
                pair_parts.append('</div>')
                if len(evs_g) > visible_ev:
                    rid = f"region-more-{gi}-events"
                    pair_parts.append(f'<button type="button" class="region-more-btn event-more" data-region-more="{rid}" '
                                      f'data-modal-title="{esc(g["name"])} · 当地热点事件">全部 {len(evs_g)} 个事件</button>')
                    pair_parts.append(f'<div class="region-more-data" id="{rid}" hidden>'
                                      + "".join(_global_event_item_html(ev) for ev in evs_g) + '</div>')
            else:
                pair_parts.append('<div class="empty">当前没有可展示的当地事件。</div></div>')
            pair_parts.append('</section></div>')
        pair_parts.append('</div>')
    else:
        global_head.append('<div class="stats">暂无全球头条。</div></div>')
        pair_parts.append('')
    parts.append('<div class="home-dashboard" id="hot">' + media_panel + community_panel + "".join(global_head) + "".join(pair_parts) + '</div>')
    parts.append('<div id="region-modal" class="region-modal" hidden>'
                 '<div class="region-modal-box" role="dialog" aria-modal="true" aria-labelledby="region-modal-title">'
                 '<div class="region-modal-head"><strong id="region-modal-title"></strong>'
                 '<button type="button" id="region-modal-close" class="region-modal-close">收起 ✕</button></div>'
                 '<div id="region-modal-body" class="region-modal-body"></div></div></div>')
    parts.append("""<script>
(function(){
  var modal=document.getElementById('region-modal');
  var body=document.getElementById('region-modal-body');
  var title=document.getElementById('region-modal-title');
  var source=null;
  if(!modal||!body) return;
  function closeModal(){
    if(source){ while(body.firstChild) source.appendChild(body.firstChild); source=null; }
    modal.hidden=true;
  }
  function openModal(btn){
    var id=btn.getAttribute('data-region-more');
    var src=document.getElementById(id);
    if(!src) return;
    closeModal();
    while(body.firstChild) body.removeChild(body.firstChild);
    while(src.firstChild) body.appendChild(src.firstChild);
    source=src;
    var grp=btn.closest('.global-group');
    var badge=grp?grp.querySelector('.region-badge'):null;
    title.textContent=btn.getAttribute('data-modal-title') || ((badge?badge.textContent:'')+' · 全部头条');
    modal.hidden=false;
  }
  document.querySelectorAll('[data-region-more]').forEach(function(btn){
    btn.addEventListener('click',function(){ openModal(btn); });
  });
  var closeBtn=document.getElementById('region-modal-close');
  if(closeBtn) closeBtn.addEventListener('click',closeModal);
  modal.addEventListener('click',function(e){ if(e.target===modal) closeModal(); });
  document.addEventListener('keydown',function(e){ if(e.key==='Escape'&&!modal.hidden) closeModal(); });
})();
</script>""")
    parts.append("""<script>
(function(){
  var tabs=document.querySelectorAll('[data-region-tab]');
  var panels=document.querySelectorAll('[data-region-panel]');
  if(!tabs.length) return;
  tabs.forEach(function(tab){
    tab.addEventListener('click',function(){
      var id=tab.getAttribute('data-region-tab');
      tabs.forEach(function(t){var on=t===tab;t.classList.toggle('active',on);t.setAttribute('aria-selected',on?'true':'false');});
      panels.forEach(function(p){p.hidden=p.getAttribute('data-region-panel')!==id;});
    });
  });
})();
</script>""")

    # 领域专区：政治 / 经济 / 军事 / 外交各自独立展示媒体头条
    if domains:
        parts.append('<div class="section-head"><h2 id="field-headlines">领域头条</h2>'
                     '<span class="sub">政治 · 经济 · 军事 · 外交</span></div>')
        parts.append('<div class="domain-grid">')
        for key, label in [("politics", "政治"), ("economy", "经济"),
                           ("military", "军事"), ("diplomacy", "外交")]:
            items = domains.get(key) or []
            parts.append(f'<section class="domain-card"><h3>{label}头条</h3>')
            if not items:
                parts.append('<div class="empty">暂无该领域头条。</div>')
            def _domain_item_html(it):
                non_cn = not _has_cjk(it.get("title") or "")
                skip = ' data-tr-skip="1"' if non_cn else ""
                return (
                    f'<div class="domain-item"{skip}><div class="gt">'
                    f'<a href="{esc(it.get("url"))}" target="_blank" rel="noopener">'
                    f'{esc(it.get("title"), 150)}</a></div>'
                    f'<div class="gm"><span class="src-name">{esc(it.get("source_name") or "未知来源")}</span> · '
                    f'{esc(_fmt_local(it.get("published")))} 北京时间</div>'
                    f'{_gtr_html(it.get("zh_t") or "", it.get("title") or "")}</div>')
            for it in items[:4]:
                parts.append(_domain_item_html(it))
            rest = items[4:]
            if rest:
                parts.append(f'<details class="domain-more"><summary>更多 {len(rest)} 条</summary>')
                for it in rest:
                    parts.append(_domain_item_html(it))
                parts.append('</details>')
            parts.append('</section>')
        parts.append('</div>')

    def topic_card(tp):
        head_parts = []
        for t in (tp.get("top") or [])[:3]:
            zh_t = t.get("zh_title") or ""
            zh_s = t.get("zh_summary") or ""
            src_name = _source_name(t.get("source_id"), sources)
            extra = ((f'<div class="tr">中文：{esc(zh_t)}</div>' if zh_t else "")
                     + (f'<div class="rsum">{esc(zh_s)}</div>' if zh_s else ""))
            head_parts.append(
                f'<div class="m"><div class="topic-headline">'
                f'<a href="{esc(t.get("url"))}" target="_blank" rel="noopener">'
                f'{esc(t.get("title"), 130)}</a></div>'
                f'<div class="topic-source">来源：<span class="src-name">{esc(src_name)}</span></div>'
                f'{extra}</div>')
        heads = "".join(head_parts)
        ctry = tp.get("countries") or ""
        follow_btn = _topic_follow_controls(tp)
        manage_btn = _topic_manage_controls(tp)
        reason = (f'<div class="m">推荐理由：{esc(tp.get("reason"))}</div>' if tp.get("reason") else "")
        meta_line = (f'{tp.get("n_events", 0)} 个事件 · {tp.get("n_articles", 0)} 篇报道 · '
                     f'{tp.get("n_sources", 0)} 个出版方 · {tp.get("n_langs", 0)} 种语言 · '
                     f'热度 {tp.get("heat", 0):.2f}')
        source_line = (f'{esc(ctry)} · ' if ctry else "") + esc(tp.get("source") or "配置")
        if tp.get("last_ts"):
            source_line += f' · 最后更新 {esc(_fmt_local(tp.get("last_ts")))}'
        terms_html = _manual_topic_terms_html(tp)
        return (
            f'<div class="ev topic-card"><div><span class="rank">◆</span>'
            f'<a class="t" href="topics/{esc(tp.get("id"))}.html">{esc(tp.get("name"))}</a></div>'
            f'<div class="m">{meta_line}</div><div class="m">{source_line}</div>'
            f'{terms_html}{reason}{heads}<div class="topic-actions topic-card-actions">{follow_btn}{manage_btn}</div></div>')

    # 已停用专题不进入任何活动专题列表，统一归入下方“历史专题”
    from .common import db as _follow_db
    from .topics import disabled_topic_ids as _disabled_topic_ids, disabled_topic_records
    try:
        _disabled_ids = _disabled_topic_ids(_follow_db())
        _disabled_topics = disabled_topic_records(_follow_db())
    except Exception:  # noqa: BLE001
        _disabled_ids, _disabled_topics = set(), []
    manual_topics = [t for t in topics if t.get("source") != "自动发现" and str(t.get("id")) not in _disabled_ids]
    auto_topics = [t for t in topics if t.get("source") == "自动发现" and str(t.get("id")) not in _disabled_ids]
    parts.append('<div class="section-head"><h2 id="topics">专题</h2>'
                 '<span class="sub">全部专题直接展示；每张卡片均可关注、更新或停用</span></div>')

    parts.append(f'<h3 class="topic-group-title" id="manual-topics">手动与配置专题 '
                 f'<span class="stats">{len(manual_topics)} 个</span></h3>')
    if manual_topics:
        parts.append('<div class="topic-grid manual-topic-grid">' + "".join(topic_card(tp) for tp in manual_topics) + '</div>')
    else:
        parts.append('<div class="empty">暂无手动或配置专题。</div>')
    parts.append(
        '<details style="margin:12px 0"><summary>＋ 创建手动专题</summary>'
        '<div style="margin-top:8px">'
        '<input id="new-topic-name" placeholder="专题名称（如：某地局势）" '
        'style="width:100%;padding:7px;border:1px solid #cbd5e1;border-radius:6px;margin:4px 0">'
        '<textarea id="new-topic-terms" rows="2" placeholder="关键词或别名，可留空由系统自动生成" '
        'style="width:100%;padding:7px;border:1px solid #cbd5e1;border-radius:6px;margin:4px 0"></textarea>'
        '<div class="topic-actions" style="margin:6px 0">'
        '<button type="button" class="follow-btn ghost" data-action="topic-suggest">获取 AI 关键词建议</button>'
        '<button class="follow-btn" data-action="topic-add">提交创建专题</button></div>'
        '<span class="follow-note">先填专题名称，点“获取 AI 关键词建议”可预览并修改；也可留空直接创建，系统会自动生成关键词</span>'
        '</div></details>')

    parts.append(f'<h3 class="topic-group-title" id="auto-topics">自动发现专题 '
                 f'<span class="stats">{len(auto_topics)} 个</span></h3>')
    if auto_topics:
        parts.append('<div class="topic-grid auto-topic-grid">' + "".join(topic_card(tp) for tp in auto_topics) + '</div>')
    else:
        parts.append('<div class="empty">暂无自动发现专题。</div>')
    parts.append('<div class="stats" style="margin-top:10px">自动专题由近期高频实体生成，仅作候选；'
                 '名称为规则或已缓存的 LLM 辅助结果，不代表已确认事实。停用后原关注状态保留，可在下方恢复。</div>')

    # 关注事件与关注专题分开显示：专题只作为专题展示，不展开成事件列表
    active_follow_topics = [t for t in topics if t.get("followed") and str(t.get("id")) not in _disabled_ids]
    try:
        _known_topics = {t.get("id") for t in active_follow_topics}
        for _r in _follow_db().execute(
                "SELECT topic_id, name, created FROM followed_topics WHERE active != 0 ORDER BY id").fetchall():
            if _r["topic_id"] not in _known_topics and _r["topic_id"] not in _disabled_ids:
                active_follow_topics.append({"id": _r["topic_id"], "name": _r["name"], "followed": True})
    except Exception:  # noqa: BLE001
        pass
    parts.append('<div class="section-head"><h2 id="follows">关注的事件</h2>'
                 '<span class="sub">单独关注的事件</span></div>')
    parts.append('<div class="stream-card">')
    if not follows:
        parts.append('<div class="empty">还没有关注事件。打开任意事件页，点击“关注事件”即可。</div>')
    for fo in follows:
        src_sum = _follow_source_summary(fo.get("id"), sources)
        src_line = f'来源：{esc(src_sum)} · ' if src_sum else ""
        parts.append(
            f'<a class="ev" href="follows/{fo["id"]}.html">'
            f'<div><span class="rank">★</span><span class="t">{esc(fo["title"], 150)}</span></div>'
            f'{_zh_line(fo.get("title_zh"))}'
            f'<div class="m">{src_line}{fo.get("n_articles", 0)} 篇 · {fo.get("n_langs", 0)} 种语言 · '
            f'{fo.get("n_sources", 0)} 个来源 · 最后更新 {esc(_fmt_local(fo.get("last_refresh")))}</div></a>')
    parts.append('</div>')

    parts.append('<div class="section-head"><h2 id="followed-topics">关注的专题</h2>'
                 '<span class="sub">专题关注单独展示，不展开为事件列表</span></div>')
    parts.append('<div class="stream-card">')
    if not active_follow_topics:
        parts.append('<div class="empty">还没有关注专题。打开任意专题页，点击“关注专题”即可。</div>')
    for tp in active_follow_topics:
        tid = tp.get("id")
        tname = tp.get("name") or tid
        tmeta = (f'{tp.get("n_events", 0)} 个事件 · {tp.get("n_articles", 0)} 篇报道 · '
                 f'{tp.get("n_sources", 0)} 个来源') if tp.get("n_events") is not None else "已关注专题"
        if tp.get("last_ts"):
            tmeta += f' · 最后更新 {_fmt_local(tp.get("last_ts"))}'
        parts.append(
            f'<a class="ev" href="topics/{esc(tid)}.html">'
            f'<div><span class="rank">◆</span><span class="t">{esc(tname, 150)}</span></div>'
            f'<div class="m">{esc(tmeta)} · 已关注</div></a>')
    parts.append('</div>')

    # 历史关注：来自云端 inactive 记录；删除按钮只在浏览器 localStorage 隐藏，不动云端与归档
    history_events, history_topics = [], []
    try:
        from .common import db as _hist_db
        _hconn = _hist_db()
        history_events = [dict(r) for r in _hconn.execute(
            "SELECT id, title, unfollowed_at FROM followed_events WHERE active = 0 "
            "ORDER BY COALESCE(unfollowed_at, '') DESC, id DESC").fetchall()]
        history_topics = [dict(r) for r in _hconn.execute(
            "SELECT topic_id, name, unfollowed_at FROM followed_topics WHERE active = 0 "
            "ORDER BY COALESCE(unfollowed_at, '') DESC, topic_id DESC").fetchall()]
    except Exception:  # noqa: BLE001
        pass
    parts.append('<div class="section-head"><h2 id="history">历史关注</h2>'
                 '<span class="sub">已取消的事件与专题分别保留；删除仅隐藏本浏览器记录，不影响归档</span></div>')
    parts.append('<h3>历史关注事件</h3>')
    parts.append('<div class="history-card" id="history-events-list">')
    if not history_events:
        parts.append('<div class="empty">暂无历史关注事件。</div>')
    for fo in history_events:
        parts.append(
            f'<div class="history-item" data-history-event="{esc(str(fo["id"]))}">'
            f'<div class="history-main"><a href="follows/{fo["id"]}.html">★ {esc(fo.get("title"), 150)}</a>'
            f'<div class="history-meta">已取消 · {esc(_fmt_local(fo.get("unfollowed_at")))}</div></div>'
            f'<button type="button" class="history-hide" data-history-hide="event" '
            f'data-history-id="{esc(str(fo["id"]))}">删除记录</button></div>')
    parts.append('</div>')
    parts.append('<h3 id="history-topics">历史专题</h3>')
    parts.append('<div class="history-card" id="history-topics-list">')
    if not history_topics and not _disabled_topics:
        parts.append('<div class="empty">暂无历史专题。</div>')
    for dp in _disabled_topics:
        did = dp.get("topic_id") or ""
        dname = dp.get("name") or did
        dsource = dp.get("source") or "配置"
        dwhen = _fmt_local(dp.get("disabled_at") or "")
        restore_url = _github_action_url("topic-restore", did)
        restore_fb = (f'<a class="follow-fallback" href="{esc(restore_url)}" target="_blank" rel="noopener">'
                      f'无需 Token 恢复</a>' if restore_url else "")
        parts.append(
            f'<div class="history-item topic-disabled-item" data-disabled-topic="{esc(did)}">'
            f'<div class="history-main"><span>◆ {esc(dname, 150)}</span>'
            f'<div class="history-meta">已停用 · {esc(dsource)}'
            + (f' · 停用时间 {esc(dwhen)}' if dwhen else '')
            + '</div></div>'
            f'<button type="button" class="topic-op" data-action="topic-restore" data-id="{esc(did)}">恢复展示</button>'
            f'{restore_fb}</div>')
    for ht in history_topics:
        parts.append(
            f'<div class="history-item" data-history-topic="{esc(ht.get("topic_id"))}">'
            f'<div class="history-main"><a href="topics/{esc(ht.get("topic_id"))}.html">◆ {esc(ht.get("name"), 150)}</a>'
            f'<div class="history-meta">已取消 · {esc(_fmt_local(ht.get("unfollowed_at")))}</div></div>'
            f'<button type="button" class="history-hide" data-history-hide="topic" '
            f'data-history-id="{esc(ht.get("topic_id"))}">删除记录</button></div>')
    parts.append('</div>')
    parts.append("""<script>
(function(){
  var KEY='eventwatch_hidden_history_v1';
  var hidden={events:[],topics:[]};
  try { var h=JSON.parse(localStorage.getItem(KEY)||'null'); if(h){hidden.events=h.events||[];hidden.topics=h.topics||[];} } catch(e) {}
  function save(){try{localStorage.setItem(KEY,JSON.stringify(hidden));}catch(e){}}
  function apply(){
    document.querySelectorAll('[data-history-event]').forEach(function(el){
      if(hidden.events.indexOf(el.getAttribute('data-history-event'))>=0) el.style.display='none';
    });
    document.querySelectorAll('[data-history-topic]').forEach(function(el){
      if(hidden.topics.indexOf(el.getAttribute('data-history-topic'))>=0) el.style.display='none';
    });
    ['history-events-list','history-topics-list'].forEach(function(cid){
      var card=document.getElementById(cid);
      if(card && !Array.prototype.some.call(card.querySelectorAll('.history-item'),function(x){return x.style.display!=='none';})){
        var msg=cid==='history-events-list'?'暂无历史关注事件（已在本浏览器隐藏）。':'暂无历史专题（已在本浏览器隐藏）。';
        if(!card.querySelector('.empty')) card.insertAdjacentHTML('beforeend','<div class="empty">'+msg+'</div>');
      }
    });
  }
  document.querySelectorAll('[data-history-hide]').forEach(function(btn){
    btn.addEventListener('click',function(){
      var kind=btn.getAttribute('data-history-hide'), id=btn.getAttribute('data-history-id');
      var arr=kind==='event'?hidden.events:hidden.topics;
      if(arr.indexOf(id)<0) arr.push(id);
      save();
      var row=btn.closest('.history-item'); if(row) row.remove();
      apply();
    });
  });
  apply();
})();
</script>""")

    # 低频内容：领域榜单、单源快讯、来源健康折叠到页面底部
    more = []
    for di, (d, label) in enumerate(DOMAIN_LABELS):
        evs = [e for e in events if (e.get("domain") or "society") == d]
        multi = [e for e in evs if e["n_sources"] >= 2]
        single = [e for e in evs if e["n_sources"] < 2]
        comm = [c for c in community if classify_domain(c.get("title", "")) == d]

        more.append(f'<div class="pane{" active" if di == 0 else ""}" id="pane-{d}">')
        more.append(f'<h2>{label} · 媒体广度榜（多源）</h2>')
        tcount = Counter()
        for e in multi:
            try:
                tcount.update(json.loads(e.get("tags") or "[]"))
            except Exception:  # noqa: BLE001
                pass
        if tcount:
            btns = '<button class="tagb active" data-tag="">全部</button>' + "".join(
                f'<button class="tagb" data-tag="{esc(t)}">{esc(t)} {n}</button>'
                for t, n in tcount.most_common(10))
            more.append(f'<div class="tagbar" data-d="{d}">{btns}</div>')
        if not multi:
            more.append('<div class="empty">暂无多源事件。</div>')
        for i, ev in enumerate(multi[:20], 1):
            ch = ev.get("community_heat") or 0
            chs = f' · 社区 {ch:.0f}' if ch > 0 else ""
            src_sum = _event_source_summary(ev, sources)
            src_line = f'来源：{esc(src_sum)} · ' if src_sum else ""
            try:
                tags = json.loads(ev.get("tags") or "[]")
            except Exception:  # noqa: BLE001
                tags = []
            more.append(f'<a class="ev multi-item" data-tags="{esc(",".join(tags))}" href="events/{ev["id"]}.html">'
                        f'<div><span class="rank">{i}</span><span class="t">{esc(ev["title"], 150)}</span></div>'
                        f'{_zh_line(ev.get("title_zh"))}'
                        f'<div class="m">{src_line}{ev["n_articles"]} 篇 · {ev["n_sources"]} 出版方 · 广度 {ev["heat"]:.2f}{chs} {_chips(ev)}{_tag_chips(ev)}</div></a>')

        more.append(f'<h2>{label} · 讨论热度榜（Hacker News / Lobsters · 英文样本）</h2>')
        ch_evs = sorted([e for e in evs if (e.get("community_heat") or 0) > 0],
                        key=lambda x: x.get("community_heat") or 0, reverse=True)[:10]
        if ch_evs:
            for i, ev in enumerate(ch_evs, 1):
                src_sum = _event_source_summary(ev, sources)
                src_line = f'来源：{esc(src_sum)} · ' if src_sum else ""
                more.append(f'<a class="ev" href="events/{ev["id"]}.html">'
                            f'<div><span class="rank">{i}</span><span class="t">{esc(ev["title"], 150)}</span></div>'
                            f'{_zh_line(ev.get("title_zh"))}'
                            f'<div class="m">{src_line}社区讨论 {ev.get("community_heat", 0):.0f} · {ev["n_sources"]} 出版方报道 {_tag_chips(ev)}</div></a>')
        elif comm:
            more.append('<div class="stats" style="margin-bottom:4px">尚未有匹配到事件；以下为社区原帖</div>')
            for i, c in enumerate(comm[:10], 1):
                pts, cm = c.get("points") or 0, c.get("comments") or 0
                url = c.get("url") or f"https://news.ycombinator.com/item?id={c.get('id')}"
                more.append(f'<div class="ev"><div><span class="rank">{i}</span>'
                            f'<a class="t" href="{esc(url)}" target="_blank" rel="noopener">{esc(c.get("title"), 140)}</a></div>'
                            f'<div class="m">{pts} 分 · {cm} 条讨论 · '
                            f'{esc((c.get("created") or "")[:16].replace("T", " "))} · {esc(c.get("source") or "Hacker News")}</div></div>')
        else:
            more.append('<div class="empty">暂无匹配的 Hacker News / Lobsters 讨论样本（英文社区样本）。</div>')

        if single:
            more.append(f'<details open><summary>单源快讯（仅一家报道，未经交叉验证，共 {len(single)} 条；含官方发布/领导人活动等）</summary>')
            for i, ev in enumerate(single[:30], 1):
                src_sum = _event_source_summary(ev, sources)
                src_line = f'<span class="src-tag">{esc(src_sum)}</span>' if src_sum else ""
                more.append(f'<a class="ev" href="events/{ev["id"]}.html">'
                            f'<div><span class="rank">{i}</span><span class="t">{esc(ev["title"], 150)}</span></div>'
                            f'{_zh_line(ev.get("title_zh"))}'
                            f'<div class="m">{src_line}单源 · {esc(ev["first_ts"][:16].replace("T", " "))} · {_chips(ev)}</div></a>')
            more.append('</details>')
        more.append('</div>')

    if health and health.get("total"):
        errs = health.get("errors") or []
        empty = health.get("empty") or []
        more.append(
            f'<details id="health"><summary>来源健康（最近抓取：{health.get("ok", 0)}/{health.get("total", 0)} 正常，'
            f'{len(errs)} 异常，{len(empty)} 空结果）</summary>')
        if errs:
            more.append('<div class="stats">异常来源（最近一次抓取失败）：</div><ul class="reports">')
            for x in errs:
                more.append(f'<li>{esc(x.get("source_name") or x.get("source_id"))}'
                            f'<div class="meta">{esc(x.get("status"))} · {esc((x.get("error") or "")[:160])}</div></li>')
            more.append('</ul>')
        if empty:
            more.append('<div class="stats">抓取成功但最近窗口无条目：</div><div class="m">'
                        + esc("、".join(str(x.get("source_name") or x.get("source_id")) for x in empty))
                        + '</div>')
        more.append('</details>')

    parts.append('<details class="more-panel" id="more">'
                 '<summary>更多：领域榜单、单源快讯与来源健康</summary>'
                 '<div class="tabs" id="hot-tabs">' + "".join(
                     f'<button class="tab{" active" if i == 0 else ""}" data-d="{d}">{label}</button>'
                     for i, (d, label) in enumerate(DOMAIN_LABELS)) + '</div>'
                 + "".join(more) + '</details>')

    parts.append("""<script>
document.querySelectorAll('.tab').forEach(function(b){b.addEventListener('click',function(){
document.querySelectorAll('.tab').forEach(function(x){x.classList.remove('active')});
document.querySelectorAll('.pane').forEach(function(x){x.classList.remove('active')});
b.classList.add('active');document.getElementById('pane-'+b.dataset.d).classList.add('active');});});
document.querySelectorAll('.tagbar').forEach(function(bar){bar.querySelectorAll('.tagb').forEach(function(btn){
btn.addEventListener('click',function(){
bar.querySelectorAll('.tagb').forEach(function(x){x.classList.remove('active')});
btn.classList.add('active');var t=btn.dataset.tag||'';
var pane=document.getElementById('pane-'+bar.dataset.d);
pane.querySelectorAll('.multi-item').forEach(function(a){var ts=a.dataset.tags||'';
a.style.display=(!t||ts.split(',').indexOf(t)>=0)?'':'none';});});});});
</script>""")
    parts.append("""<script>
(function(){
  function titleOf(btn){var row=btn.closest('.gtr-row');var el=row&&row.querySelector('.gtr');return (el&&el.getAttribute('data-source-title'))||'';}
  function apply(btn,z){var row=btn.closest('.gtr-row');var el=row&&row.querySelector('.gtr');if(el){el.textContent='中文：'+z;el.classList.remove('gtr-pending');}}
  function initCachedButtons(){
    document.querySelectorAll('[data-global-translate]').forEach(function(btn){
      var text=titleOf(btn); if(!text)return;
      var z=window.EWTr&&window.EWTr.cached(text); if(z) apply(btn,z);
    });
  }
  document.addEventListener('click',function(e){
    var btn=e.target.closest&&e.target.closest('[data-global-translate]'); if(!btn)return;
    var text=titleOf(btn); if(!text)return;
    var cached=window.EWTr&&window.EWTr.cached(text); if(cached){ apply(btn,cached); return; }
    if(btn.dataset.loading==='1')return;
    if(!window.EWTr){ btn.textContent='翻译服务不可用'; return; }
    btn.dataset.loading='1'; btn.disabled=true; btn.textContent='翻译中...';
    window.EWTr.translate(text).then(function(z){ apply(btn,z); btn.dataset.loading=''; btn.disabled=false; btn.textContent='翻译'; })
      .catch(function(){ btn.dataset.loading=''; btn.disabled=false; btn.textContent='翻译失败，重试'; });
  });
  initCachedButtons();
})();
</script>""")
    parts.append('<footer>项目 A · 事件观察台：广度=出版方去重×权重×48h衰减；讨论=社区帖 points+评论（独立于媒体，不进事实层）。领域由关键词分类。</footer>')
    parts.append(_action_ui_script() + '</body></html>')
    return "".join(parts)


def _world_svg() -> str:
    W, H = 660, 340
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="none">'
            f'<rect width="{W}" height="{H}" fill="#f8fafc"/>'
            f'<path d="{WORLD_MAP_PATHS}" fill="#e2e8f0" stroke="#cbd5e1" stroke-width="0.4" fill-rule="evenodd"/></svg>')


TOPICS_OUT = OUT / "topics"


def render_topic(tp: dict, events: list[dict], sources: dict) -> str:
    arts = _dedupe_articles(tp.get("articles") or [])
    ev_by_id = {e["id"]: e for e in events}
    evs = [ev_by_id[i] for i in (tp.get("event_ids") or []) if i in ev_by_id]
    evs.sort(key=lambda e: e.get("heat", 0), reverse=True)
    pcounts = Counter()
    lcounts = Counter()
    for a in arts:
        src = sources.get(a.get("source_id"), {})
        pub = src.get("publisher") or a.get("source_id") or "?"
        pcounts[pub] += 1
        lcounts[LANG_NAMES.get(a.get("lang"), a.get("lang") or "?")] += 1

    top_parts = []
    for t in (tp.get("top") or [])[:5]:
        zh_t = t.get("zh_title") or ""
        zh_s = t.get("zh_summary") or ""
        src_name = _source_name(t.get("source_id"), sources)
        extra = ((f'<div class="tr">中文：{esc(zh_t)}</div>' if zh_t else "")
                 + (f'<div class="rsum">{esc(zh_s)}</div>' if zh_s else ""))
        top_parts.append(
            f'<li><span class="src-tag">{esc(src_name)}</span>'
            f'<a href="{esc(t.get("url"))}" target="_blank" rel="noopener">{esc(t.get("title"), 150)}</a>{extra}</li>')
    top_html = f'<h2>当前头条</h2><ul class="reports">{"".join(top_parts)}</ul>' if top_parts else ""

    ev_rows = []
    for ev in evs[:12]:
        ev_rows.append(
            f'<div class="ev rel-ev">'
            f'<div><a class="t" href="../events/{esc(ev["id"])}.html">{esc(ev.get("title"), 150)}</a></div>'
            f'<div class="m">{ev.get("n_articles", 0)} 篇报道 · {ev.get("n_sources", 0)} 个独立来源 · '
            f'热度 {float(ev.get("heat") or 0):.2f}</div></div>')
    ev_html = (f'<h2>相关事件（{len(evs)}）</h2>' + "".join(ev_rows)) if ev_rows else \
        '<h2>相关事件</h2><div class="empty">当前没有可展示的事件。</div>'

    art_rows = []
    for a in arts[:40]:
        src = sources.get(a.get("source_id"), {})
        when = _fmt_local(a.get("published"))
        art_rows.append(
            f'<li><a href="{esc(a.get("url"))}" target="_blank" rel="noopener">{esc(a.get("title"), 160)}</a>'
            f'<div class="meta">{esc(src.get("name", a.get("source_id")))} · '
            f'{esc(LANG_NAMES.get(a.get("lang"), a.get("lang") or ""))} · {esc(when)} 北京时间</div></li>')
    art_html = f'<h2>最新报道（{len(arts)} 篇）</h2><ul class="reports">{"".join(art_rows)}</ul>' if art_rows else \
        '<h2>最新报道</h2><div class="empty">暂无报道。</div>'

    brief = tp.get("brief") or ""
    brief_btn = (f'<button type="button" class="follow-btn" data-action="topic-analyze" data-id="{esc(tp.get("id"))}">'
                 + ('重新生成 AI 分析' if brief else '获取 AI 分析') + '</button>')
    brief_body = (f'<div style="font-size:14px;line-height:1.8;background:#f8fafc;padding:10px 12px;border-radius:8px">{esc(brief)}</div>'
                  if brief else '<div class="empty">暂无 AI 简要分析；点击按钮按当前专题内容生成。</div>')
    brief_html = (
        '<h2>专题简要分析</h2><div class="stats">AI 基于当前标题样本生成，仅辅助理解，不构成事实确认。</div>'
        f'<div style="margin:6px 0">{brief_btn}</div>{brief_body}')
    reason = (f'<div class="stats">推荐理由：{esc(tp.get("reason"))}</div>' if tp.get("reason") else "")
    meta = (f'{tp.get("n_articles", 0)} 篇报道 · {tp.get("n_sources", 0)} 个出版方 · '
            f'{tp.get("n_langs", 0)} 种语言 · {tp.get("n_events", 0)} 个事件 · '
            f'{esc(tp.get("source") or "配置")}')
    countries = "".join(f'<span class="chip c">{esc(_country_zh(c))}</span>'
                        for c in (tp.get("countries") or "").split(",") if c)
    # 专题局部地图：相关事件发生地 + 报道媒体所在区域
    occ_counter = Counter()
    for ev in evs:
        codes = [c.strip() for c in (ev.get("countries") or "").split(",") if c.strip()]
        if codes and codes[0] in COUNTRIES:
            occ_counter[codes[0]] += 1  # 只按主要发生国统计，避免把他国提及当作发生地
    if not occ_counter:
        for c in (tp.get("countries") or "").split(","):
            c = c.strip()
            if c in COUNTRIES:
                occ_counter[c] += 1
    occ = [c for c, _ in occ_counter.most_common(6)]
    media_counter = Counter(sources.get(a.get("source_id"), {}).get("country") for a in arts)
    mcodes = [c for c, _ in media_counter.most_common() if c in COUNTRIES]
    # 同一发生地点可能对应多个事件：按热度取首个事件作为橙点跳转目标
    occ_links: dict[str, str] = {}
    for ev in evs:
        for c in (ev.get("countries") or "").split(","):
            c = c.strip()
            if c in occ:
                occ_links.setdefault(c, f'../events/{ev["id"]}.html')
    return (_head(f'{tp.get("name")} · 专题', "page-medium",
                  canonical=f'https://zuoleijiang.github.io/news/a/topics/{tp.get("id")}.html',
                  description=f'事件观察台专题：{tp.get("name")}，包含当前头条、相关事件、最新报道与出版方分布。')
            + f'<a class="back" href="../index.html">← 返回热点榜</a> · <a class="back" href="../archive/index.html">事件观察台归档</a>'
            + f'<header><h1>{esc(tp.get("name"))}</h1><div class="sub">{meta}</div>'
              f'<div class="stats">话题热度 {float(tp.get("heat") or 0):.2f}'
              + (f' · 最后更新 {esc(_fmt_local(tp.get("last_ts")))}（北京时间）' if tp.get("last_ts") else '')
              + f'</div>{reason}'
              f'<div class="stats">{countries}</div>'
              + _manual_topic_terms_html(tp)
              + f'<div class="stats topic-actions" style="margin-top:8px">{_topic_follow_controls(tp)}{_topic_manage_controls(tp)}</div></header>'
            + _local_map_html(occ, mcodes, "相关事件发生地与媒体点阵", occ_links=occ_links)
            + brief_html + _logic_tree_html("topic", tp.get("id")) + top_html + ev_html
            + '<h2>出版方分布</h2><div>'
            + "".join(f'<span class="chip">{esc(str(k))} {v}</span>' for k, v in pcounts.most_common(12))
            + '</div><h2>语言分布</h2><div>'
            + "".join(f'<span class="chip">{esc(str(k))} {v}</span>' for k, v in lcounts.most_common())
            + '</div>' + art_html
            + '<footer>项目 A · 事件观察台 · 专题为关键词/实体聚合层，点击事件/报道查看原文。</footer>'
            + _action_ui_script() + '</body></html>')


def _write_ai_artifacts(events, community, meta, follows, topics, regions, official, domains) -> None:
    """写出供搜索引擎/其它 AI 读取的 llms.txt、summary.md、sitemap.xml、robots.txt。"""
    base = "https://zuoleijiang.github.io/news"
    day = now_cn().strftime("%Y-%m-%d")
    lines = [
        "# 事件观察台", "",
        f"> 更新时间：{now_cn().strftime('%Y-%m-%d %H:%M')}（北京时间）｜文章 {meta.get('articles', 0)} · "
        f"事件 {meta.get('events', 0)} · 来源 {meta.get('sources', 0)} · 社区 {meta.get('community', 0)}", "",
        "事件观察台是一个独立的全球热点观察项目：按标题相似度聚合多源新闻事件，并提供全事件地图、"
        "媒体/社区热点、全球头条、政治/经济/军事/外交领域头条、专题和关注事件流。", "",
        "## 页面结构", "",
        "- 顶部：全事件地图（按发生地聚合当前全部事件）",
        "- 左栏：媒体热点与社区热点；右栏：按区域划分的全球头条",
        "- 领域头条：政治、经济、军事、外交四个独立专区",
        "- 专题：手动/配置专题与自动发现专题全部直接展示，均可关注、更新和停用；已停用专题可在主页管理区恢复",
        "- 个人关注事件流：关注事件及其相关报道", "",
        "## 全球头条 · 中国官方发布", "",
    ]
    for it in (official or [])[:15]:
        lines.append(f"- [{(it.get('title') or '').strip()}]({it.get('url') or ''}) — "
                     f"{it.get('source_name') or ''}（{it.get('section') or ''}）")
    lines.append("")
    for rg in regions or []:
        items = rg.get("items") or []
        if not items:
            continue
        lines.append(f"### {rg.get('name') or ''}")
        lines.append("")
        for it in items[:3]:
            zh = it.get("zh_title") or ""
            extra = f"｜中文：{zh}" if zh else ""
            lines.append(f"- [{it.get('title') or ''}]({it.get('url') or ''}) — "
                         f"{it.get('source_name') or ''}{extra}")
        lines.append("")
    if domains:
        lines.append("## 领域头条")
        lines.append("")
        for key, label in [("politics", "政治"), ("economy", "经济"),
                           ("military", "军事"), ("diplomacy", "外交")]:
            lines.append(f"### {label}")
            lines.append("")
            for it in (domains.get(key) or [])[:8]:
                zh = it.get("zh_t") or ""
                extra = f"｜中文：{zh}" if zh else ""
                lines.append(f"- [{it.get('title') or ''}]({it.get('url') or ''}) — "
                             f"{it.get('source_name') or ''}{extra}")
            lines.append("")
    if topics:
        lines.append("## 专题")
        lines.append("")
        for tp in topics[:12]:
            lines.append(f"- [{tp.get('name') or ''}]({base}/a/topics/{tp.get('id')}.html) — "
                         f"{tp.get('n_articles', 0)} 篇报道，{tp.get('n_sources', 0)} 个来源")
        lines.append("")
    if follows:
        lines.append("## 关注事件")
        lines.append("")
        for fo in follows:
            lines.append(f"- [{fo.get('title') or ''}]({base}/a/follows/{fo.get('id')}.html) — "
                         f"{fo.get('n_articles', 0)} 篇报道")
        lines.append("")
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")

    llms = [
        "# 事件观察台", "",
        "> 独立项目，不与学术日报混杂。事件观察台以中文展示全球时政、科技、社会热点事件。", "",
        "## 入口", "",
        f"- [事件观察台首页]({base}/a/index.html)  ",
        f"- [事件观察台归档]({base}/a/archive/index.html)  ",
        f"- [今日归档]({base}/a/archive/{day}.html)  ",
        f"- [机器可读摘要]({base}/a/summary.md)  ",
        f"- [Sitemap]({base}/sitemap.xml)", "",
        "## 机器可读文件", "",
        f"- [summary.md]({base}/a/summary.md)：当前全球头条、领域头条、专题与关注事件摘要",
        f"- [sitemap.xml]({base}/sitemap.xml)：站点 URL 列表", "",
        "## 使用说明", "",
        "AI 可直接读取 summary.md 获取当前内容；交互式阅读请使用首页。"
        "页面包含全事件地图、媒体/社区热点、按区域划分的全球头条、政治/经济/军事/外交领域头条、"
        "手动/自动专题和关注事件流。",
    ]
    (OUT / "llms.txt").write_text("\n".join(llms), encoding="utf-8")

    urls = [f"{base}/a/index.html", f"{base}/archive.html", f"{base}/a/archive/index.html",
            f"{base}/a/summary.md", f"{base}/a/llms.txt", f"{base}/a/archive/{day}.html"]
    for tp in topics or []:
        if tp.get("id"):
            urls.append(f"{base}/a/topics/{tp.get('id')}.html")
    for fo in follows or []:
        if fo.get("id"):
            urls.append(f"{base}/a/follows/{fo.get('id')}.html")
    for ev in events or []:
        if ev.get("id"):
            urls.append(f"{base}/a/events/{ev.get('id')}.html")
    seen = set()
    rows = []
    for u in urls:
        if u in seen:
            continue
        seen.add(u)
        rows.append(f"<url><loc>{html.escape(u)}</loc><lastmod>{day}</lastmod></url>")
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(rows) + "\n</urlset>\n", encoding="utf-8")
    (OUT / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")


def write_all(events, community, meta, sources_by_id, follows=None, topics=None, regions=None,
              official=None, health=None, domains=None) -> str:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "world.svg").write_text(_world_svg(), encoding="utf-8")
    domain_items = [it for items in (domains or {}).values() for it in items]
    hot_items = sorted([e for e in events if (e.get("n_sources") or 0) >= 2],
                       key=lambda e: e.get("heat") or 0, reverse=True)[:6]
    hot_community = sorted([e for e in events if (e.get("community_heat") or 0) > 0],
                           key=lambda e: e.get("community_heat") or 0, reverse=True)[:5]
    try:
        from .global_translate import attach_global_titles
        attach_global_titles(official, regions, hot_items + hot_community + domain_items)
    except Exception as e:  # noqa: BLE001
        print("global title translation failed:", e)
    (OUT / "index.html").write_text(
        render_index(events, community, meta, follows, topics, regions, official, health,
                     domains=domains, sources=sources_by_id), encoding="utf-8")
    from .common import db
    try:
        follow_rows = db().execute(
            "SELECT id, seed_event_id, active FROM followed_events").fetchall()
        fmap = {r["seed_event_id"]: r["id"] for r in follow_rows if (r["active"] or 0) != 0}
        cmap = {r["seed_event_id"] for r in follow_rows if (r["active"] or 0) == 0}
    except Exception:  # noqa: BLE001
        fmap, cmap = {}, set()
    anchor_cache = {e["id"]: entity_anchors(e.get("title") or "") for e in events}
    token_cache = {e["id"]: tokens(e.get("title") or "") for e in events}
    related_map = {}
    for ev in events:
        base_a, base_t = anchor_cache[ev["id"]], token_cache[ev["id"]]
        scored = []
        for o in events:
            if o["id"] == ev["id"]:
                continue
            shared = base_a & anchor_cache[o["id"]]
            sim = jaccard(base_t, token_cache[o["id"]])
            if not shared and sim < 0.40:
                continue
            score = len(shared) * 2.0 + sim
            if score < 0.55:
                continue
            scored.append((score, o, shared))
        scored.sort(key=lambda x: x[0], reverse=True)
        related_map[ev["id"]] = [
            {"id": o["id"], "title": o.get("title") or "", "title_zh": o.get("title_zh") or "",
             "n_sources": o.get("n_sources", 0),
             "first_ts": o.get("first_ts") or "", "followed_id": fmap.get(o["id"]),
             "shared": sorted(shared)}
            for _, o, shared in scored[:6]
        ]
    comm_tokens = [(c, tokens(c.get("title") or ""), entity_anchors(c.get("title") or ""))
                   for c in (community or []) if c.get("title")]
    comm_map = {}
    for ev in events:
        en_toks = [tokens(m.get("title") or "") for m in ev["members"] if m.get("lang") == "en"]
        ev_anchors = set()
        for m in ev["members"]:
            ev_anchors |= entity_anchors(m.get("title") or "")
        if not en_toks and not ev_anchors:
            continue
        hits = []
        for c, ct, ca in comm_tokens:
            best, shared = 0.0, 0
            for t in en_toks:
                if not ct or not t:
                    continue
                sim = 0.5 * jaccard(ct, t) + 0.5 * (len(ct & t) / min(len(ct), len(t)))
                best = max(best, sim)
                shared = max(shared, len(ct & t))
            shared_a = ev_anchors & ca
            if best >= 0.5 or (best >= 0.35 and shared >= 3) or len(shared_a) >= 1:
                hits.append((best + len(shared_a) * 0.6
                             + (float(c.get("points") or 0) + 2.0 * float(c.get("comments") or 0)) / 100000.0, c))
        hits.sort(key=lambda x: x[0], reverse=True)
        comm_map[ev["id"]] = [c for _, c in hits[:6]]
    TOPICS_OUT.mkdir(parents=True, exist_ok=True)
    for tp in (topics or []):
        (TOPICS_OUT / f"{tp['id']}.html").write_text(
            render_topic(tp, events, sources_by_id), encoding="utf-8")
    for ev in events:
        members = ev["members"]
        (EVENTS_OUT / f"{ev['id']}.html").write_text(
            render_event(ev, members, sources_by_id, followed_id=fmap.get(ev["id"]),
                         related=related_map.get(ev["id"], []),
                         community_posts=comm_map.get(ev["id"], []),
                         canceled=ev["id"] in cmap), encoding="utf-8")
    try:
        _write_ai_artifacts(events, community, meta, follows, topics, regions, official, domains)
    except Exception as e:  # noqa: BLE001
        print("AI artifacts failed:", e)
    return str(OUT / "index.html")


LANG_NAMES = {"en": "英文", "zh": "中文", "ru": "俄语", "ar": "阿拉伯语", "es": "西语",
              "fr": "法语", "tr": "土耳其语", "ja": "日语", "ko": "韩语", "de": "德语",
              "pt": "葡语", "hi": "印地语", "fa": "波斯语", "it": "意语", "id": "印尼语"}


def render_follow(f: dict, articles: list, sources: dict) -> str:
    titles = {a["title"] for a in articles}
    lang_counts = Counter(a["lang"] for a in articles)
    src_count = len({_pub_name(a, sources) for a in articles})
    mtypes = sorted({a["mtype"] for a in articles})
    mcodes = [c for c, _ in Counter(a["country"] for a in articles).most_common()]
    occ_counter = Counter()
    for a in articles:
        for c in detect_countries((a["title"] or "") + " " + (a.get("summary") or "")):
            occ_counter[c] += 1
    occ = [c for c, _ in occ_counter.most_common(4)]

    matrix = _matrix_html(articles, sources)

    lang_chips = "".join(f'<span class="chip">{esc(LANG_NAMES.get(k, k))} {v}</span>'
                         for k, v in lang_counts.most_common())
    tl = []
    tl_kept, rep_counts = _timeline_groups(articles)
    for a in tl_kept:
        dt = parse_dt(a["published"])
        when = to_local(dt) if dt else a["published"]
        src = sources.get(a["source_id"], {})
        extra = (f'<span class="chip">+{rep_counts[a["id"]]} 转载</span>'
                 if rep_counts.get(a.get("id")) else "")
        tl.append(f'<li><span class="when">{esc(when)}</span>'
                  f'<a href="{esc(a["url"])}" target="_blank" rel="noopener">{esc(a["title"])}</a>'
                  f'<span class="src">{esc(src.get("name", a["source_id"]))} · '
                  f'{esc(LANG_NAMES.get(a["lang"], a["lang"]))}</span>{extra}</li>')
    reports = []
    for a in sorted(articles, key=lambda x: -(x.get("weight") or 0)):
        src = sources.get(a["source_id"], {})
        reports.append(f'<li><a href="{esc(a["url"])}" target="_blank" rel="noopener">{esc(a["title"])}</a>'
                       f'<div class="meta">{esc(src.get("name", a["source_id"]))} · {esc(src.get("city", ""))} · '
                       f'{esc(a["country"])} · {esc(a["mtype"])} · {esc(LANG_NAMES.get(a["lang"], a["lang"]))}</div></li>')
    occ_chips = "".join(f'<span class="chip c">{esc(_country_zh(c))}</span>' for c in occ)

    # AI 分析（六段式，带引用校验）
    ai_html = ""
    analysis = None
    try:
        analysis = json.loads(f.get("analysis") or "null")
    except Exception:  # noqa: BLE001
        analysis = None
    if isinstance(analysis, dict) and isinstance(analysis.get("analysis"), dict):
        a = analysis["analysis"]
        ev_map = {f"E{i}": (x.get("url") or "") for i, x in enumerate(
            sorted(articles, key=lambda z: z["published"]), 1)}
        cmap = {c["id"]: (c.get("url") or "") for c in analysis.get("community") or []}

        def _refs(ids, m):
            out = []
            for x in ids or []:
                u = m.get(x) or ""
                if u:
                    out.append(f'<a class="chip" href="{esc(u)}" target="_blank" rel="noopener" data-tr-skip="1">{esc(x)}</a>')
                else:
                    out.append(f'<span class="chip">{esc(x)}</span>')
            return "".join(out)

        def _items(sec):
            items = a.get(sec) or []
            if not items:
                return '<div class="stats">—</div>'
            rows = []
            for it in items:
                when = f'<b>{esc(it.get("date"))}</b> ' if it.get("date") else ""
                rows.append(f'<div class="ai-li">{when}{esc(it.get("text"))} '
                            f'{_refs(it.get("evidence"), ev_map)}</div>')
            return "".join(rows)

        po = a.get("public_opinion") or {}
        po_html = (esc(po.get("summary") or "—") + " " + _refs(po.get("evidence"), cmap)) if po.get("summary") else "—"
        gaps = a.get("gaps") or []
        gaps_html = ("<ul>" + "".join(f"<li>{esc(g)}</li>" for g in gaps) + "</ul>") if gaps else '<div class="stats">—</div>'
        gen = (analysis.get("generated") or "")[:16].replace("T", " ")
        ai_html = (f'<h2>AI 分析（六段式，仅基于上述证据）</h2>'
                   f'<div class="stats">生成 {esc(gen)} · 证据 {analysis.get("evidence_count", 0)} 条 · '
                   f'社区 {analysis.get("community_count", 0)} 条 · 校验丢弃 {analysis.get("dropped_assertions", 0)} 条断言 · '
                   f'引用编号可点击到原文</div>'
                   f'<h3>① 已确认事实</h3>{_items("confirmed_facts")}'
                   f'<h3>② 各方表述差异</h3>{_items("differences")}'
                   f'<h3>③ 未证实与冲突</h3>{_items("unverified")}'
                   f'<h3>④ 时间线脉络</h3>{_items("timeline")}'
                   f'<h3>⑤ 舆论概览（仅社区，非事实）</h3><div class="ai-li">{po_html}</div>'
                   f'<h3>⑥ 信息缺口与待验证</h3>{gaps_html}')
    else:
        ai_html = ('<h2>AI 分析</h2><div class="stats">尚未生成 AI 分析：请点击上方“事件更新”'
                   f'（开发者命令：<code>python -m src.analyze {f["id"]}</code>）</div>')

    active = (f.get("active", 1) or 0) != 0
    unfollow = _github_unfollow_url(f["id"]) if active else ""
    refresh = _github_action_url("update-event", f.get("seed_event_id")) if active and f.get("seed_event_id") else ""
    refresh_html = (
        f'<button class="follow-btn" data-action="update-event" data-id="{esc(f.get("seed_event_id"))}">事件更新</button>'
        f'<span class="follow-note">一次完成抓取、聚合和 AI 分析；完成后刷新查看</span>'
        + (f' <a class="follow-fallback" href="{esc(refresh)}" target="_blank" rel="noopener">无需 Token：GitHub 提交</a>'
           if refresh else "")
        if refresh else ""
    )
    unfollow_html = (
        f'<button class="follow-btn ghost" data-action="unfollow" data-id="{f["id"]}">取消关注</button>'
        f'<span class="follow-note">一键取消；保留历史内容，不再新增</span>'
        + (f' <a class="follow-fallback" href="{esc(unfollow)}" target="_blank" rel="noopener">无法直连？GitHub 提交</a>'
           if unfollow else "")
        if unfollow else ""
    )
    status_html = "" if active else (
        f'<div class="stats" style="color:#b45309">已取消关注（历史内容保留，不再新增内容）'
        f'{" · " + esc((f.get("unfollowed_at") or "")[:16].replace("T", " ")) if f.get("unfollowed_at") else ""}</div>'
    )
    return (_head(f["title"], "page-medium",
                  canonical=f'https://zuoleijiang.github.io/news/a/follows/{f["id"]}.html',
                  description=f'事件观察台关注事件：{f["title"]}，包含跨语种报道时间线、媒体矩阵与 AI 分析。') +
            f'<a class="back" href="../index.html">← 返回热点榜</a> · <a class="back" href="../archive/index.html">事件观察台归档</a>'
            f'<div class="stats">{refresh_html} {unfollow_html}</div>'
            f'<div id="action-status" class="stats" style="color:#0f766e"></div>'
            + status_html +
            f'<header><h1>{esc(f["title"])}</h1>'
            f'<div class="sub">{len(articles)} 篇报道 · {src_count} 个独立来源 · {len(lang_counts)} 种语言</div>'
            f'<div class="stats">发生地：{occ_chips or "未识别"}｜关注于 {esc(_fmt_local(f.get("created")))}（北京时间） · '
            f'最后更新 {esc(_fmt_local(f.get("last_refresh")))}（北京时间）</div></header>'
            + _local_map_html(occ, mcodes, "事件发生地与媒体点阵",
                              occ_links=({c: f'../events/{f["seed_event_id"]}.html' for c in occ}
                                         if f.get("seed_event_id") else None))
            + ai_html +
            f'<h2>语言分布</h2><div>{lang_chips or "无"}</div>'
            f'<h2>媒体报道矩阵（跨语种）</h2>{matrix or "<div class=empty>无</div>"}'
            f'<h2>时间线（北京时间 · 新→旧）</h2><ul class="tl">{"".join(tl)}</ul>'
            f'<h2>全部报道</h2><ul class="reports">{"".join(reports)}</ul>'
            f'<footer>关注事件 · 跨语种聚合：关键词扩展召回 + LLM 边界判定；结果可能有误，以原文为准。</footer>'
            + _action_ui_script() + '</body></html>')


def write_follow(f: dict, articles: list, sources: dict) -> str:
    d = OUT / "follows"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{f['id']}.html"
    path.write_text(render_follow(f, articles, sources), encoding="utf-8")
    return str(path)
