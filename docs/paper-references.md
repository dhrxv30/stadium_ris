# RIS Reference Literature

The following works inform the project's modeling assumptions and
interpretation. Their results are not numerical targets when geometries or
channel assumptions differ from this project's simulator.

The project's finite-resolution phase states and passive steering are
conceptually aligned with Wu and Zhang (arXiv:1810.03961) and Huang et al.
(arXiv:1809.05397). Its path-loss assumptions are considered alongside Tang et
al. (arXiv:1911.05326, arXiv:2101.08607), and its direct-plus-RIS propagation
alongside Zhou et al. (arXiv:2109.11820). These references inform the model's
scope; the project's specific codebook and channel parameters remain its own
and are validated independently rather than represented as reproductions.

| ID | Reference | Venue | Identifier | Relevance |
|---|---|---|---|---|
| wu2020_joint_beamforming | Qingqing Wu, Rui Zhang, *Intelligent Reflecting Surface Enhanced Wireless Network via Joint Active and Passive Beamforming* | IEEE Transactions on Wireless Communications | [arXiv:1810.03961](https://arxiv.org/abs/1810.03961) | Joint active/passive beamforming and passive phase optimization. |
| direnzo2020_smart_radio | Marco Di Renzo, Alessio Zappone, Merouane Debbah, Mohamed-Slim Alouini, Chau Yuen, Julien de Rosny, Sergei Tretyakov, *Smart Radio Environments Empowered by Reconfigurable Intelligent Surfaces: How it Works, State of Research, and Road Ahead* | IEEE Journal on Selected Areas in Communications | [arXiv:2004.09352](https://arxiv.org/abs/2004.09352)<br>[DOI:10.1109/JSAC.2020.3007211](https://doi.org/10.1109/JSAC.2020.3007211) | System concepts, physical modeling, research state, and open problems. |
| wu2019_towards | Qingqing Wu, Rui Zhang, *Towards Smart and Reconfigurable Environment: Intelligent Reflecting Surface Aided Wireless Network* | IEEE Communications Magazine | [arXiv:1905.00152](https://arxiv.org/abs/1905.00152)<br>[DOI:10.1109/MCOM.001.1900107](https://doi.org/10.1109/MCOM.001.1900107) | IRS hardware concept, applications, and hybrid network architecture. |
| basar2019_survey | Ertugrul Basar, Marco Di Renzo, Julien de Rosny, Merouane Debbah, Mohamed-Slim Alouini, Rui Zhang, *Wireless Communications Through Reconfigurable Intelligent Surfaces* | IEEE Access | [arXiv:1906.09490](https://arxiv.org/abs/1906.09490)<br>[DOI:10.1109/ACCESS.2019.2935192](https://doi.org/10.1109/ACCESS.2019.2935192) | Communication-theory fundamentals and RIS-assisted link behavior. |
| huang2019_energy | Chongwen Huang, Alessio Zappone, George C. Alexandropoulos, Merouane Debbah, Chau Yuen, *Reconfigurable Intelligent Surfaces for Energy Efficiency in Wireless Communication* | IEEE Transactions on Wireless Communications | [arXiv:1810.06934](https://arxiv.org/abs/1810.06934)<br>[DOI:10.1109/TWC.2019.2922609](https://doi.org/10.1109/TWC.2019.2922609) | Energy-efficient phase control and practical RIS power modeling. |
| tang2020_path_loss | Wankai Tang, Ming Zheng Chen, Xiangyu Chen, Jun Yan Dai, Yu Han, Marco Di Renzo, Yong Zeng, Shi Jin, Qiang Cheng, Tie Jun Cui, *Wireless Communications with Reconfigurable Intelligent Surface: Path Loss Modeling and Experimental Measurement* | IEEE Transactions on Wireless Communications | [arXiv:1911.05326](https://arxiv.org/abs/1911.05326)<br>[DOI:10.1109/TWC.2021.3077189](https://doi.org/10.1109/TWC.2021.3077189) | Measured path loss and experimental RIS propagation. |
| tang2021_mmwave_path_loss | Wankai Tang, Xiangyu Chen, Ming Zheng Chen, Jun Yan Dai, Yu Han, Marco Di Renzo, Shi Jin, Qiang Cheng, Tie Jun Cui, *Path Loss Modeling and Measurements for Reconfigurable Intelligent Surfaces in the Millimeter-Wave Frequency Band* | IEEE Transactions on Communications | [arXiv:2101.08607](https://arxiv.org/abs/2101.08607)<br>[DOI:10.1109/TCOMM.2022.3193400](https://doi.org/10.1109/TCOMM.2022.3193400) | Refined RIS path-loss modeling and millimeter-wave measurements. |
| zhou2021_multipath | Ruya Zhou, Xiangyu Chen, Wankai Tang, Xiao Li, Shi Jin, Ertugrul Basar, Qiang Cheng, Tie Jun Cui, *Modeling and Measurements for Multi-path Mitigation with Reconfigurable Intelligent Surfaces* | European Conference on Antennas and Propagation | [arXiv:2109.11820](https://arxiv.org/abs/2109.11820)<br>[DOI:10.23919/EuCAP53622.2022.9769365](https://doi.org/10.23919/EuCAP53622.2022.9769365) | Direct-plus-assisted propagation and multipath mitigation. |
| huang2018_low_resolution | Chongwen Huang, George C. Alexandropoulos, Alessio Zappone, Merouane Debbah, Chau Yuen, *Energy Efficient Multi-User MISO Communication using Low Resolution Large Intelligent Surfaces* | IEEE GLOBECOM | [arXiv:1809.05397](https://arxiv.org/abs/1809.05397) | Low-resolution phase states and energy-efficient RIS operation. |
| tang2020_mimo | Wankai Tang, Jun Yan Dai, Ming Zheng Chen, Kai-Kit Wong, Xiao Li, Xinsheng Zhao, Shi Jin, Qiang Cheng, Tie Jun Cui, *MIMO Transmission Through Reconfigurable Intelligent Surface: System Design, Analysis, and Implementation* | IEEE Journal on Selected Areas in Communications | [arXiv:1912.09955](https://arxiv.org/abs/1912.09955)<br>[DOI:10.1109/JSAC.2020.3007055](https://doi.org/10.1109/JSAC.2020.3007055) | RIS hardware implementation and MIMO transmission constraints. |
| tang2021_reciprocity | Wankai Tang, Xiangyu Chen, Ming Zheng Chen, Jun Yan Dai, Yu Han, Shi Jin, Qiang Cheng, Geoffrey Ye Li, Tie Jun Cui, *On Channel Reciprocity in Reconfigurable Intelligent Surface Assisted Wireless Network* | IEEE Wireless Communications | [arXiv:2103.03753](https://arxiv.org/abs/2103.03753)<br>[DOI:10.1109/MWC.001.2100136](https://doi.org/10.1109/MWC.001.2100136) | Channel reciprocity assumptions and RIS-assisted TDD considerations. |

## Primary CAAF source

**Confidence-Aware Adaptive Feedback for RIS Configuration Tracking Under Receiver Mobility**, supplied as `CAAF_RIS_Camera_Ready.docx`. This source supplies the CAAF model and reported numerical points. Those points
are source context, not project targets. Reproducing its separate Monte Carlo
study is outside this project's validation scope; the project validates its own
codebook and channel calculations against independent formulas.
