"""Rebuild the two Day 29 maps with requests, numpy, matplotlib, shapely 2 and pyproj."""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Patch
import numpy as np
from pyproj import Transformer
import requests
from shapely import contains_xy, union_all
from shapely.geometry import shape
from shapely.ops import transform

HERE = Path(__file__).resolve().parent
STATIONS = "https://data.bharatlas.com/transport/transit/Urban_Rail_Stations.1b284617.geojson"
WARD_FILE = HERE.parent / "bengaluru-metro-wards/wards.geojson"
projection = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)
response = requests.get(STATIONS, timeout=35)
response.raise_for_status()
stations = [s for s in response.json()["features"] if s["properties"]["city"] == "Bengaluru"]
assert len(stations) == len({(s["properties"]["osm_type"], s["properties"]["osm_id"]) for s in stations}) == 88
points_km = np.array([projection.transform(*s["geometry"]["coordinates"][:2]) for s in stations]) / 1000
wards = json.loads(WARD_FILE.read_text(encoding="utf-8"))["features"]
assert len(wards) == 369
boundary = transform(projection.transform, union_all([shape(w["geometry"]) for w in wards]))
xmin,ymin,xmax,ymax = np.array(boundary.bounds) / 1000
x0,y0 = (np.floor(np.minimum([xmin,ymin], points_km.min(axis=0))/2)*2-2).astype(int)
x1,y1 = (np.ceil(np.maximum([xmax,ymax], points_km.max(axis=0))/2)*2+2).astype(int)
extent = [x0,x1,y0,y1]
xs,ys = np.meshgrid(np.arange(x0,x1)+0.5, np.arange(y0,y1)+0.5)
inside = contains_xy(boundary, xs*1000, ys*1000)
dist = np.full(xs.shape, np.inf)
for px,py in points_km:
    dist = np.minimum(dist, np.hypot(xs-px,ys-py))
counts = np.zeros(xs.shape,dtype=int)
for px,py in points_km:
    counts[int(np.floor(py))-y0, int(np.floor(px))-x0] += 1
coarse = counts.reshape(counts.shape[0]//2,2,counts.shape[1]//2,2).sum(axis=(1,3))
assert counts.sum() == coarse.sum() == 88
summary = dict(points=len(stations), fine=int(np.count_nonzero(counts)), coarse=int(np.count_nonzero(coarse)),
               centres=int(inside.sum()), within2=int((inside & (dist <= 2)).sum()))
(HERE/"summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
with (HERE/"cells.csv").open("w",newline="",encoding="utf-8") as dest:
    w = csv.writer(dest)
    w.writerow(["centre_easting_m","centre_northing_m","station_points","centre_in_wards","nearest_station_km"])
    for east,north,n,within,d in zip(xs.flat,ys.flat,counts.flat,inside.flat,dist.flat):
        w.writerow([int(east*1000),int(north*1000),int(n),int(within),round(float(d),4)])

ink, paper = "#17333b", "#fcfaf4"
plt.rcParams.update({"font.family":"DejaVu Sans", "text.color":ink, "axes.titlecolor":ink})

def draw(filename, panels, title, subtitle, palette, levels, legend_labels):
    fig, axes = plt.subplots(1,len(panels),figsize=(10.4 if len(panels)==2 else 6.25,7.0),squeeze=False)
    fig.set_facecolor(paper)
    fig.subplots_adjust(left=.035,right=.965,bottom=.16,top=.80,wspace=.12)
    for ax,(values,caption) in zip(axes.flat,panels):
        ax.set_facecolor(paper)
        ax.imshow(values,extent=extent,origin="lower",interpolation="nearest",
                  cmap=ListedColormap(palette),norm=BoundaryNorm(levels,len(palette)))
        for polygon in getattr(boundary, "geoms", [boundary]):
            bx,by = polygon.exterior.xy
            ax.plot(np.asarray(bx)/1000,np.asarray(by)/1000,color="#5d6966",lw=.55)
        ax.set_title(caption,loc="left",fontsize=10,fontweight="bold",pad=7)
        ax.set_xlim(x0,x1)
        ax.set_ylim(y0,y1)
        ax.set_aspect("equal")
        ax.axis("off")
        ax.plot([x0+1,x0+11],[y0+.6,y0+.6],color=ink,lw=2)
        ax.text(x0+1,y0+1.4,"10 km",fontsize=8)
        ax.text(.98,.98,"N ↑",transform=ax.transAxes,ha="right",va="top",fontsize=9)
    fig.text(.045,.958,"BENGALURU   /   #30DAYMAPCHALLENGE   /   RASTER",fontsize=9,color="#397369",weight="bold")
    fig.text(.045,.894,title,fontsize=20 if len(panels)>1 else 17,weight="bold")
    fig.text(.045,.846,subtitle,fontsize=10)
    handles=[Patch(facecolor=c,edgecolor="#808a82",linewidth=.5,label=l) for c,l in zip(palette,legend_labels)]
    fig.legend(handles=handles,loc="lower center",bbox_to_anchor=(.5,.085),frameon=False,ncol=len(handles),fontsize=9,handlelength=1.1,columnspacing=1.4)
    fig.text(.045,.054,"Station points © OpenStreetMap contributors (ODbL), via bharatlas, Nov 2026.",fontsize=7.5)
    fig.text(.045,.031,"Ward outlines: OpenCity / Oorvani Foundation (CC0).  Map: ModuMath.",fontsize=7.5)
    fig.savefig(HERE/filename,dpi=155,facecolor=paper)
    plt.close(fig)

draw("station-counts.png", [(counts,"1 km cells  ·  %d occupied" % summary["fine"]),
                            (coarse,"2 km cells  ·  %d occupied" % summary["coarse"])],
     "Same stations, different pixels","All 88 mapped station points appear in each panel.",
     ["#f4f2e8","#73b4a4","#21777c","#153e58"],[-.5,.5,1.5,2.5,100],["0 stations","1","2","3 or more"])
distance_bins = np.digitize(dist,[1,2,4],right=True)
draw("nearest-station.png",[(np.ma.masked_where(~inside,distance_bins),"Distance from each 1 km cell centre")],
     "How far to a station point?","Straight-line distance inside the ward boundary.",
     ["#0b5961","#57a699","#efce7b","#c77b4b"],[-.5,.5,1.5,2.5,3.5],["≤ 1 km","1–2 km","2–4 km","> 4 km"])
print(summary)
