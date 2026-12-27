"""Verified titles and identifiers for the CAAF project's supporting literature."""

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class PaperReference:
    reference_id: str
    title: str
    authors: str
    arxiv_id: str
    doi: str = ""
    venue: str = ""
    relevance: str = ""


PAPER_REFERENCES: Tuple[PaperReference, ...] = (
    PaperReference(
        "wu2020_joint_beamforming",
        "Intelligent Reflecting Surface Enhanced Wireless Network via Joint Active and Passive Beamforming",
        "Qingqing Wu, Rui Zhang",
        "1810.03961",
        doi="",
        venue="IEEE Transactions on Wireless Communications",
        relevance="Joint active/passive beamforming and passive phase optimization.",
    ),
    PaperReference(
        "direnzo2020_smart_radio",
        "Smart Radio Environments Empowered by Reconfigurable Intelligent Surfaces: How it Works, State of Research, and Road Ahead",
        "Marco Di Renzo, Alessio Zappone, Merouane Debbah, Mohamed-Slim Alouini, Chau Yuen, Julien de Rosny, Sergei Tretyakov",
        "2004.09352",
        "10.1109/JSAC.2020.3007211",
        "IEEE Journal on Selected Areas in Communications",
        "System concepts, physical modeling, research state, and open problems.",
    ),
    PaperReference(
        "wu2019_towards",
        "Towards Smart and Reconfigurable Environment: Intelligent Reflecting Surface Aided Wireless Network",
        "Qingqing Wu, Rui Zhang",
        "1905.00152",
        "10.1109/MCOM.001.1900107",
        "IEEE Communications Magazine",
        "IRS hardware concept, applications, and hybrid network architecture.",
    ),
    PaperReference(
        "basar2019_survey",
        "Wireless Communications Through Reconfigurable Intelligent Surfaces",
        "Ertugrul Basar, Marco Di Renzo, Julien de Rosny, Merouane Debbah, Mohamed-Slim Alouini, Rui Zhang",
        "1906.09490",
        "10.1109/ACCESS.2019.2935192",
        "IEEE Access",
        "Communication-theory fundamentals and RIS-assisted link behavior.",
    ),
    PaperReference(
        "huang2019_energy",
        "Reconfigurable Intelligent Surfaces for Energy Efficiency in Wireless Communication",
        "Chongwen Huang, Alessio Zappone, George C. Alexandropoulos, Merouane Debbah, Chau Yuen",
        "1810.06934",
        "10.1109/TWC.2019.2922609",
        "IEEE Transactions on Wireless Communications",
        "Energy-efficient phase control and practical RIS power modeling.",
    ),
    PaperReference(
        "tang2020_path_loss",
        "Wireless Communications with Reconfigurable Intelligent Surface: Path Loss Modeling and Experimental Measurement",
        "Wankai Tang, Ming Zheng Chen, Xiangyu Chen, Jun Yan Dai, Yu Han, Marco Di Renzo, Yong Zeng, Shi Jin, Qiang Cheng, Tie Jun Cui",
        "1911.05326",
        "10.1109/TWC.2021.3077189",
        "IEEE Transactions on Wireless Communications",
        "Measured path loss and experimental RIS propagation.",
    ),
    PaperReference(
        "tang2021_mmwave_path_loss",
        "Path Loss Modeling and Measurements for Reconfigurable Intelligent Surfaces in the Millimeter-Wave Frequency Band",
        "Wankai Tang, Xiangyu Chen, Ming Zheng Chen, Jun Yan Dai, Yu Han, Marco Di Renzo, Shi Jin, Qiang Cheng, Tie Jun Cui",
        "2101.08607",
        "10.1109/TCOMM.2022.3193400",
        "IEEE Transactions on Communications",
        "Refined RIS path-loss modeling and millimeter-wave measurements.",
    ),
    PaperReference(
        "zhou2021_multipath",
        "Modeling and Measurements for Multi-path Mitigation with Reconfigurable Intelligent Surfaces",
        "Ruya Zhou, Xiangyu Chen, Wankai Tang, Xiao Li, Shi Jin, Ertugrul Basar, Qiang Cheng, Tie Jun Cui",
        "2109.11820",
        "10.23919/EuCAP53622.2022.9769365",
        "European Conference on Antennas and Propagation",
        "Direct-plus-assisted propagation and multipath mitigation.",
    ),
    PaperReference(
        "huang2018_low_resolution",
        "Energy Efficient Multi-User MISO Communication using Low Resolution Large Intelligent Surfaces",
        "Chongwen Huang, George C. Alexandropoulos, Alessio Zappone, Merouane Debbah, Chau Yuen",
        "1809.05397",
        "",
        "IEEE GLOBECOM",
        "Low-resolution phase states and energy-efficient RIS operation.",
    ),
    PaperReference(
        "tang2020_mimo",
        "MIMO Transmission Through Reconfigurable Intelligent Surface: System Design, Analysis, and Implementation",
        "Wankai Tang, Jun Yan Dai, Ming Zheng Chen, Kai-Kit Wong, Xiao Li, Xinsheng Zhao, Shi Jin, Qiang Cheng, Tie Jun Cui",
        "1912.09955",
        "10.1109/JSAC.2020.3007055",
        "IEEE Journal on Selected Areas in Communications",
        "RIS hardware implementation and MIMO transmission constraints.",
    ),
    PaperReference(
        "tang2021_reciprocity",
        "On Channel Reciprocity in Reconfigurable Intelligent Surface Assisted Wireless Network",
        "Wankai Tang, Xiangyu Chen, Ming Zheng Chen, Jun Yan Dai, Yu Han, Shi Jin, Qiang Cheng, Geoffrey Ye Li, Tie Jun Cui",
        "2103.03753",
        "10.1109/MWC.001.2100136",
        "IEEE Wireless Communications",
        "Channel reciprocity assumptions and RIS-assisted TDD considerations.",
    ),
)


def render_reference_markdown() -> str:
    lines = [
        "# RIS Reference Literature",
        "",
        "The following works inform the project's modeling assumptions and",
        "interpretation. Their results are not numerical targets when geometries",
        "or channel assumptions differ from this project's simulator.",
        "",
        "| ID | Reference | Venue | Identifier | Relevance |",
        "|---|---|---|---|---|",
    ]
    for paper in PAPER_REFERENCES:
        identifier = f"[arXiv:{paper.arxiv_id}](https://arxiv.org/abs/{paper.arxiv_id})"
        if paper.doi:
            identifier += f"<br>[DOI:{paper.doi}](https://doi.org/{paper.doi})"
        lines.append(
            "| "
            + " | ".join((
                paper.reference_id,
                f"{paper.authors}, *{paper.title}*",
                paper.venue or "Preprint/proceeding",
                identifier,
                paper.relevance,
            ))
            + " |"
        )
    lines.extend([
        "",
        "## Primary CAAF source",
        "",
        "Confidence-Aware Adaptive Feedback for RIS Configuration Tracking Under",
        "Receiver Mobility, supplied as `CAAF_RIS_Camera_Ready.docx`. This source",
        "supplies the CAAF model and reported numerical points. Those points are",
        "reported as source context, not project targets; reproducing its separate",
        "Monte Carlo study is outside this project's validation scope.",
        "",
    ])
    return "\n".join(lines)
