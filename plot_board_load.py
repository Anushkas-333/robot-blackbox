"""Plot only complete, comparable feature-model USB load trials."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from board_results import results
from pathlib import Path


def plot():
    runs = [r for r in results() if r["samples"]==60000 and r["build"] in ("Original","IRAM")]
    # Preserve the original paired comparison when new builds are added.
    runs=[r for r in runs if r["sha256"] in {
        "0A5E18D5B4E268787E820F2FA2259F6D3D460CB6CB307F67EE5747894F597C17",
        "6C29BBB9C63E16C45CE1B7AD7D596C19031B86B1A8A67480BFDAD55CC43010CA"}]
    if len({r["sha256"] for r in runs})!=2:
        raise ValueError("Expected the two identified builds")
    groups={}
    for r in runs:
        groups.setdefault((r["build"],r["load"]),[]).append(r)
    fig,axes=plt.subplots(1,2,figsize=(11.6,5),dpi=165)
    fig.set_facecolor("#f6f9fa")
    fig.subplots_adjust(left=.07,right=.975,top=.73,bottom=.22,wspace=.24)
    title="#143747"
    fig.text(.047,.895,"ESP32-S3   /   Serial capture under load",fontsize=18,weight="bold",color=title)
    fig.text(.047,.823,"Same 60-second torque replay  •  60,000 samples per run  •  11 incident windows per run",fontsize=10,color="#495f6b")
    for ax in axes:
        ax.set_facecolor("#f6f9fa")
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0,labelcolor="#435769",pad=6)
        ax.grid(axis="y",color="#d9e2e6",linewidth=.8)
        ax.set_axisbelow(True)
        ax.set_xticks(range(4),["0%","25%","50%","75%"])
        ax.set_xlabel("Nominal background load",labelpad=7,color="#435769")
        ax.set_xlim(-.6,3.6)
    a,b=axes
    a.set_title("Missing samples",loc="left",color=title,weight="bold",fontsize=12,pad=12)
    b.set_title("Updated firmware  /  event processing (ms)",loc="left",color=title,weight="bold",fontsize=12,pad=12)
    a.set_ylim(0,160)
    a.set_yticks([0,32,64,96,128])
    b.set_ylim(0,13)
    for j,load in enumerate([0,25,50,75]):
        for build,x,color in [("Original",j-.18,"#bc5230"),("IRAM",j+.18,"#007b70")]:
            trials=groups[build,load]
            val=max(r["missing"] for r in trials)
            a.bar(x,val,width=.32,color=color,label=("Original" if build=="Original" else "Updated") if j==0 else None)
            if not val:a.plot(x,0,"o",markersize=5,color=color,clip_on=False)
            a.text(x,val+5,str(val),ha="center",color=color,fontsize=10,weight="bold")
        row=groups["IRAM",load][-1]
        for k,color,label,off in [("median_ms","#007b70","Median",-.18),("max_ms","#668399","Maximum",.18)]:
            val=row[k]
            b.bar(j+off,val,width=.32,color=color,label=label if j==0 else None)
            b.text(j+off,val+.28,f"{val:.2f}",ha="center",fontsize=8,color=title)
    for ax in axes:ax.legend(frameon=False,ncol=2,loc="upper left",fontsize=9)
    fig.text(.047,.04,"Original 75% run performed twice with identical loss. Other settings tested once per build. Load is a task setting.",fontsize=9,color="#495f6b")
    fig.savefig(Path("docs")/"board_load.png")
    plt.close(fig)


if __name__=="__main__":
    plot()
