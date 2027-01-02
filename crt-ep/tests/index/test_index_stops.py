"""Stops, concurrent access, and the guard of STORE_FORMAT for the index.

    python crt-ep/tests/index/test_index_stops.py                  run version guard + all stops
    python crt-ep/tests/index/test_index_stops.py --print-digests  print current EXPECTED_FORMAT and EXPECTED_DIGESTS
    python crt-ep/tests/index/test_index_stops.py --counterproofs  verify each stop fails when its injection is switched off

Every stop and concurrency schedule is forced by a replaced function or barrier in `reach.py`, never by a sleep.
Only `reach.py` imports the index. Known stop findings live in `known.py` (`STOP_KNOWN`).
"""

from __future__ import annotations

import gc
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import known as K  # noqa: E402
import reach  # noqa: E402
import test_index_oracle as O  # noqa: E402
import workspace as W  # noqa: E402

EXPECTED_FORMAT = 18
# Of the sources under that number. When they are newer than it, the reason why it stays goes here.
# 2027-01-02: `merge.py` renames the event process of a layer that is folded; nothing the index takes from it (`layers_in_order`, `Layer`, `js_string_list`) is touched.
# 2027-01-02: `look.py` can say how it would be after a change, and where it differs from another one, and leaves out the files of an apply under way, which lie in the workspace folder; `workspace.py` reads the descriptor of a package in a function of its own. What both say of the disk is the same.
# 2027-01-02: `traits.py` answers one question more, which keys it knows; what it says for an entry is the same.
EXPECTED_DIGESTS: dict[str, dict[str, str]] = {
    "extractors": {
        "creatio-knowledge-base/no-code/tools/creatio_schemas/__init__.py": "a33be214253668e2e95ba59328fa66be05a03f8fce97916ae0a502f7e509efc5",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/classicui/__init__.py": "47537b8adeadbf67409f9cbe2f8a2585104d7fbbfbf62424564e5393b417f7e1",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/classicui/schema.py": "73ae4526bbc85a039d22ceaeaf186fc784717aab531ec754dbcb8aa066897fe0",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/csharp/__init__.py": "13eaae84b3811e41a672b88c4bdb5034e7251a4611cee54a96b357736aa1791c",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/csharp/source.py": "9756104f4e3d701ec357f1df0698d0b46ff77e0417849b6215c778b2b70b5402",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/data/__init__.py": "bbd01b4926731f994e175c7ee04d3a3992251630fdbbc798dc2795a91f8ebb7a",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/data/binding.py": "70109557614753f760fc2e1cb70591a05da15e4ab273620084dfd78624ca6692",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/dcm/__init__.py": "ad9b0775f3e6061a3d5deb770465db42bf032ba9eaab9af20d447b6b0f4499a1",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/dcm/schema.py": "0d965f142017a8075da139b35beee9be4d844c81de78eb31fda4da0bfbe67c86",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/__init__.py": "df37d3ec8841af73a5b97b8709ed696e7e4ecd1bf383a55ba76702974dd82057",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/body.py": "8fb5d1c62135e8ea93ef8bb6bd0e7a91afa6a73556a614b6bb4c9ed440b2e640",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/columns_resolve.py": "aaa4578006d49524e7525a4a0d5d198182675783067d7978775342fe5e434752",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/core.py": "e8bb739e6db5580fd578a8f64cc403bb2b4562eee489c6067650424a58466cbc",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/deps.py": "64f4e590e8c7e11c0b43a99543290251201dda503d95d21836d715ba5d798c13",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/index.py": "aced4921c60aa246cc43c1692b84d115ecc6a577f3a07e0e9af7393e7163cfc7",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/merge.py": "8487455869d13ec9498206519a2e089b6350a7a16a29b2614a5850bab5640b6f",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/queries.py": "6bd142d225087b98359800a69cfd83caceac1b24708322d2470497513c9d825a",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/registry.py": "6dabc7f591b4f89669187a0b9d9112f15ba4d2412eb92d4b6d088819c1db8047",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/diff.py": "d16c137fbe69563cbd7b325ea6b842376b5738a12e0e3b9646e5ee2003c8ff4a",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/expressions/__init__.py": "2758e81fa07081fb5cdf5601d0570adb7fac375ba6d1a7abe724765ec09b37c8",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/expressions/conditions.py": "1946cc4917c30c887364140a669b42f5406fcd48ce4a19b8300c0b1ad7e52166",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/expressions/metapath.py": "86a5a5aa75ffc694c8f08be829e9c1b3a72ed242df0ee0eee5080a52cf0f6e7d",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/expressions/render.py": "ffababfc235a2ffb872fbacbc320461c1fa781c7002a3ba986b8202226c55a39",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/files.py": "883210a4c487b24611c6a5ef01bce8c9418a3215ecb75095183cf7200459cf37",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/filters.py": "e509d9e3a24677d00d8829928ec6deb9baf99e2aab3b11611c8236398787dd95",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/page/__init__.py": "91b3ba8e236c1053b505e333a79241e191392b815f82b82fa2438a4232773538",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/page/schema.py": "c792fa22e6bc6efc010222bef48a462d09eee76ae6856432d18c99b279588a22",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/process/__init__.py": "2317410e3a963fc9260bb1980b0f0dbfb60cd6704b7553ca3a45d4ec4bb91679",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/process/catalog.py": "28d744a30d7b3273e91e1e6fb1010797eaf986e76f2a55a019b10ce59e6e3a1f",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/process/expressions.py": "bd1a0d82dee9d3b16f620c8125ab911ffb3f701486adb6da399a12824c6ee79c",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/process/schema.py": "6c19c88289a6d5e043bd8cbf801d8ed08d2ed94e0087ecb2d525c3d80cd99017",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/resources.py": "59c7678535b99cd0d3f930d107a14dada1dc580e1ae9d95dc0c156aeb491e2ed",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/rules/__init__.py": "070d32ae8a0a349947dff6b5546838c7b682ce8a67d7fb24d6cca654a30db254",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/rules/actions.py": "1417b8a66b2c5536c0902c2899819e4d1d3692b5f5e7cc749983e6677d765a25",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/rules/builder.py": "967c1b569a25f70d58d4f974f4f07d28e2d6d76367c9ba58123c21113ce9b821",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/rules/cases.py": "47254d42c2d0f10bb414b99ba91ea882fd80dd8bcee4145fb31af7cc90960842",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/rules/engine.py": "dbea24b9960f38eda41d7cf765aa13fffa1baf33fb76f867b48a2440a9eaa94a",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/rules/merge.py": "bb464e87c0c2a4e0e227bbda62d3c5eb8f73751495cf988083005513a00325c5",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/rules/model.py": "17d2faf2ba51bf76a92710a27715cf15521c432bb8b70e62ae08eb4350a62d04",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/rules/schema.py": "d0a5a2a7ea9ccc2e171e91e949f595c5d043cebe93287c69b11c7887af8cccad",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/rules/storage.py": "b9d65faf5236b7784d069f1f234fd1972b4b87f7eee198296105cde73a3cec78",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/schema.py": "d58efe3f52d6b384029fdb7c9fe2e38945b5b5ab0e1980d135a9ceae62b6a760",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/sqlscript.py": "8a63e2592915a8c70ca5de5c94da42fd0007e7a40137393f2d924013fa7ab0a9",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/text.py": "c10973f16ab812d0d6d95c4a2fbcf3e30476e4a7bc292082cc5bf875d46c872c",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/usertask/__init__.py": "77899771a33400d360c11765950b9484b59fabb528a80fc9e67dcc3d5c2d77cd",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/usertask/schema.py": "71d6640135d9d6ce845b86d02f548fee28af3699ee8624097960a9f1e1a1047f",
        "crt-ep/crt_ep/application/index/build.py": "8d77ee705fa2af0ab22cde622d342e444a084d68e1817e30d09c6aa670a28db1",
        "crt-ep/crt_ep/application/ports/files.py": "745f1562cb25416ec47dddadaa0b3de7e8afa3c5b5d237dab43676aa386adaf7",
        "crt-ep/crt_ep/application/ports/kinds.py": "2b1ae676ce65017fd14b542010ddc548794d57a67bba919784f3ff2db2269742",
        "crt-ep/crt_ep/application/ports/store.py": "b2335d93891c0ad62cb138a742eae4b57ada505b2151085e0ff376e7c8996e0c",
        "crt-ep/crt_ep/domain/csharp/outline.py": "84ac90363e84c6403a6f0771d3d1ff1fccd1aaacd74bef2d879d8f4c0f8d195d",
        "crt-ep/crt_ep/domain/csharp/type_places.py": "8ead7a9202f5e4ba31eeb79cbf3bc6890d1e3e98cd76f56d45fec47aa7aec202",
        "crt-ep/crt_ep/domain/schema/references.py": "c8ae1e6c88cf602d5ac48477de93e8ad80b463ab811f488ce61577f6334c49ac",
        "crt-ep/crt_ep/infrastructure/files/csharp.py": "44731eba1e4cbb76dc052be2a7f72addfb64790e8b17bd2c65931d448feae7c9",
        "crt-ep/crt_ep/infrastructure/files/files.py": "4ffb248979c021fe02ff5f4a9a90128c3dbdf3e2d797eba1b3d061bae19f4e81",
        "crt-ep/crt_ep/infrastructure/legacy/kinds.py": "e398dbbb466202d9bbc06f37f9a0f8472e12e06082c7f7e6b295fb7a79a856e3",
        "crt-ep/crt_ep/shared/text.py": "680a0de5926fd959126e0b98f41c461af220f05a62d7c5f3abd019a43adbf0e9",
    },
    "resolution": {
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/__init__.py": "5ef28ee41c549ee8149563e011482f4b6fc99b47572ba507519461eafe2afe8e",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/hierarchy.py": "72851a286215ca36b092502d16addb68a2e7646c64a45d2ee7fdefe014109239",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/schema.py": "b62711799446cb5ca12f65241d23fe716131c22fec7b252f225422363c490acf",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/workspace.py": "2ee9a725daa5c13ea48fd00110d71aec28cf99d9f93c180c8af8f50418b95b80",
        "crt-ep/crt_ep/application/index/coordinator.py": "3b0d6c7a67d527a0b4bd1fe635f0c9f0a0069b8a26953526d85c5c7eb29b3ba4",
        "crt-ep/crt_ep/application/index/inputs.py": "6cd224fc971dba3bdcc0d06f37bd4eaec14ce66eb30e640d69be6f4323326748",
        "crt-ep/crt_ep/application/index/plan.py": "7f07029afd68a2e0041a5364312334d5212bdbf826fbf55cc75422173353cda3",
        "crt-ep/crt_ep/application/index/symbols.py": "676ac61389ce6826cfea19c129a437a4475999bfdcbee5e79f5916e8c44b67d6",
        "crt-ep/crt_ep/domain/object/traits.py": "3e3a6fd9101eb4a694754b4541bb99231ceb593d250e58fd10ef045404d534fa",
        "crt-ep/crt_ep/domain/package/model.py": "01ca4e664f8cd39c2f5935a3c1c7ac993449f49ff4249b42a5d7a8b99832c7ff",
        "crt-ep/crt_ep/domain/process/traits.py": "4c838dc1b964d0d3ec97f10fe362692d5e6d1b6702f6dcfbfa4bb1617d552dc2",
        "crt-ep/crt_ep/domain/schema/identity.py": "41b8106b80535301b3463dcdb133df93ba26252f149f2d9bb05766842407f7e6",
        "crt-ep/crt_ep/domain/schema/layers.py": "0018bb406c68c4ca68632b889b648ed0a68558e79a2d64b70255342fce44b0a5",
        "crt-ep/crt_ep/domain/schema/model.py": "5b2220be181960c0c247a7019189cb73ef230195e81f46a095154eae6c7957b8",
        "crt-ep/crt_ep/domain/schema/names.py": "fb4b34c4df2f2498662ff0a079e5510043da0b396dcf088ac502358dcae852c6",
        "crt-ep/crt_ep/infrastructure/files/formats.py": "a8300794e2e8441c8d0b38b8e2977a5d970058de16d65a9ae058e01d88b5467a",
        "crt-ep/crt_ep/infrastructure/files/look.py": "196b55dd3408be9b5f10c3f9c59137f1d0dc22329d4afea79b77f34deb62e0df",
        "crt-ep/crt_ep/infrastructure/files/project.py": "812443e48c11dad0359d31a8754e091d6ff8e58d27c705c412a8c80d60af0a8f",
        "crt-ep/crt_ep/infrastructure/files/scan.py": "b77219e97ba4f3d0e381f52dd1c8f255bcf1bd3bf6bca1f2db8e544b50911250",
        "crt-ep/crt_ep/infrastructure/files/store.py": "d4a4dcab11e6066ffaf216d8f8692e71ad5065c345ed9308f746c2a124c58eae",
        "crt-ep/crt_ep/infrastructure/files/workspace.py": "047657b2c1d1fd5e1483ac26be413f813744d310b4b20a4948606e208a517b97",
        "crt-ep/crt_ep/infrastructure/index/store.py": "0c657e1dae481ad0eb0e91ed988381ae30dbde500b9c1b7211c23e45e267c07a",
        "crt-ep/crt_ep/infrastructure/index/tables.py": "09759b0569f8bfd4c0f35feb7a478b6265ab718997c06ad006bb05e654f5a8c7",
        "crt-ep/crt_ep/infrastructure/site/installation.py": "43cbbaf89da041e370b1bca09e873d3de61be098dc7132537ffb2e7a20f2c396",
        "crt-ep/crt_ep/interfaces/index.py": "0feef2cf9454148e744dfcebf25e4ecb03b3d794cee2c1fd80f51bbb360cc99f",
    },
    "stock_catalogue": {
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/assets/BaseEntity.metadata.json": "b16d7a0e97e9c7cb9e1eeb5059f2744c0598c4ee1f3643e830c96e7083296f6f",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/assets/BaseLookup.metadata.json": "d66dca0aa8c9e587afddf135c7df05f59a682d1d69ab39393b40d37ae63776c2",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/assets/File.metadata.json": "2d3a6cc6e6fe0b5968c3201430fa46f68bfa87bf22c728ba1e2ba69f88497442",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/assets/entities_8.2.3.json": "7af411bb31221094364fa8e4c39cde147f85f891fccfd171a1994d6545ec6428",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/assets/entities_8.3.2.json": "9ffc0306fdc374cfbaf2c4e9b581cb62233d8ec9abdbddd34784a939f2470259",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/assets/stock_columns_8.3.2.json": "7ac42cccfcc2a42744f3a1b0e26df38c6110571796c99cd80a5a1338830ce0ee",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/assets/stock_lookups_8.2.3.json": "ef2df506ba3516b3100e2d2bbbea971d51f84fc25834713973948652a6cce8c5",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/assets/stock_lookups_8.3.2.json": "1baad7da02093912426b8a1dccc971079f8228d2d23bca27a2e134de20b79bd5",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/assets/stock_operations_8.3.2.json": "05d68444e7d2a6bbdaf461c895bb897100a4df917d6eefa3c30aeb1ae3c772ad",
        "creatio-knowledge-base/no-code/tools/creatio_schemas/entity/catalog.py": "09a9a8ad2c011a62341eb8fff9d110238fcb856064c1a580553dce9374cc8898",
    },
}

# Every module of `creatio_schemas` / `crt_ep` loaded during a workspace build must be in EXPECTED_DIGESTS or here with a reason.
VERSION_EXEMPTIONS: dict[str, str] = {
    "creatio-knowledge-base/no-code/tools/creatio_schemas/classicui/write.py": "Classic UI write helpers; never called while reading schemas for the index.",
    "creatio-knowledge-base/no-code/tools/creatio_schemas/clio.py": "Clio CLI wrapper; never invoked during local workspace indexing.",
    "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/layers.py": "Live-environment layer comparison; unused by local workspace indexing.",
    "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/platform.py": "Legacy tree platform pass; crt_ep uses crt_ep/infrastructure/site/installation.py.",
    "creatio-knowledge-base/no-code/tools/creatio_schemas/describe/store.py": "Legacy tree SQLite store; crt_ep uses crt_ep/infrastructure/index/store.py.",
    "creatio-knowledge-base/no-code/tools/creatio_schemas/environment.py": "Remote environment client; never called during local workspace indexing.",
    "creatio-knowledge-base/no-code/tools/creatio_schemas/records.py": "Write-time schema record builders; unused when reading schemas.",
    "creatio-knowledge-base/no-code/tools/creatio_schemas/refactor.py": "Schema rename/move refactor helper; unused during indexing.",
    "crt-ep/crt_ep/__init__.py": "Package marker docstring only.",
    "crt-ep/crt_ep/application/__init__.py": "Package marker docstring only.",
    "crt-ep/crt_ep/application/index/__init__.py": "Package marker docstring only.",
    "crt-ep/crt_ep/application/index/passes.py": "The command index: it starts the refresh and the two passes; no entry is made in it.",
    "crt-ep/crt_ep/application/index/queries.py": "The three questions; no entry is made in them.",
    "crt-ep/crt_ep/application/ports/__init__.py": "Package marker docstring only.",
    "crt-ep/crt_ep/application/ports/site.py": "Remote site port protocol; unused by local workspace indexing.",
    "crt-ep/crt_ep/domain/__init__.py": "Package marker docstring only.",
    "crt-ep/crt_ep/domain/csharp/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/domain/object/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/domain/package/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/domain/process/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/domain/schema/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/domain/schema/captions.py": "Part of the model of a whole schema; no entry is made from it.",
    "crt-ep/crt_ep/domain/schema/constants.py": "Part of the model of a whole schema; no entry is made from it.",
    "crt-ep/crt_ep/domain/schema/diff.py": "Part of the model of a whole schema; no entry is made from it.",
    "crt-ep/crt_ep/domain/schema/rules.py": "Part of the model of a whole schema; no entry is made from it.",
    "crt-ep/crt_ep/infrastructure/__init__.py": "Package marker docstring only.",
    "crt-ep/crt_ep/infrastructure/files/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/infrastructure/index/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/infrastructure/legacy/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/infrastructure/site/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/infrastructure/site/site_pass.py": "What a site has beyond the workspace (env=); unused by local workspace indexing.",
    "crt-ep/crt_ep/interfaces/__init__.py": "Package marker docstring only.",
    "crt-ep/crt_ep/interfaces/text/__init__.py": "Empty package marker.",
    "crt-ep/crt_ep/interfaces/text/index.py": "The words of the answers.",
    "crt-ep/crt_ep/shared/__init__.py": "Package marker docstring only.",
    "crt-ep/crt_ep/shared/errors.py": "Cross-layer exception types only; no entry is made in it.",
    "crt-ep/crt_ep/shared/json_text.py": "It renders JSON and finds repeated keys; reading is json.loads.",
}


# ---------- version test (point 6 & item 14) ----------

def _check_versions(
    actual_fmt: int,
    actual_sources: dict[str, dict[str, str]],
    expected_fmt: int,
    expected_sources: dict[str, dict[str, str]],
    loaded_modules: set[str],
    exemptions: dict[str, str],
) -> list[str]:
    errors: list[str] = []
    watched = {rel for files in actual_sources.values() for rel in files}
    unlisted = sorted(loaded_modules - watched - set(exemptions))
    if unlisted:
        errors.append(
            "loaded modules neither watched nor exempted (add to reach.versioned_sources or VERSION_EXEMPTIONS): "
            + ", ".join(unlisted)
        )
    overlap = sorted(watched & set(exemptions))
    if overlap:
        errors.append("modules listed in both watched sources and VERSION_EXEMPTIONS: " + ", ".join(overlap))

    changed: list[str] = []
    for group in sorted(set(expected_sources) | set(actual_sources)):
        exp_map = expected_sources.get(group, {})
        act_map = actual_sources.get(group, {})
        for rel in sorted(set(exp_map) | set(act_map)):
            if exp_map.get(rel) != act_map.get(rel):
                changed.append(f"{group}: {rel}")
    if changed and actual_fmt == expected_fmt:
        errors.append(
            "a source changed (" + "; ".join(changed) + "): raise STORE_FORMAT in infrastructure/index/tables.py, or write above EXPECTED_DIGESTS why not"
            " (fresh digests: python crt-ep/tests/index/test_index_stops.py --print-digests)"
        )
    elif actual_fmt != expected_fmt:
        errors.append(
            f"STORE_FORMAT changed {expected_fmt} -> {actual_fmt}; update EXPECTED_FORMAT and EXPECTED_DIGESTS"
            " (python crt-ep/tests/index/test_index_stops.py --print-digests)"
        )
    return errors


def print_digests() -> None:
    """Print the current `EXPECTED_FORMAT` and `EXPECTED_DIGESTS` block."""
    print(f"EXPECTED_FORMAT = {reach.index_format()}")
    print("EXPECTED_DIGESTS: dict[str, dict[str, str]] = {")
    for group, files in sorted(reach.versioned_sources().items()):
        print(f'    "{group}": {{')
        for rel, digest in sorted(files.items()):
            print(f'        "{rel}": "{digest}",')
        print("    },")
    print("}")


def test_version_guard() -> None:
    """Point 6 & Item 14: every loaded module is watched or exempted; changing any watched source without raising STORE_FORMAT fails."""
    actual_fmt = reach.index_format()
    actual_sources = reach.versioned_sources()
    with tempfile.TemporaryDirectory(prefix="crt-ep-vguard-", ignore_cleanup_errors=True) as td:
        ws = W.build_small_workspace(Path(td) / "ws")
        W.write_text_raw(ws / "project.json", json.dumps({"culture": "en-US", "environment": {"platformVersion": "8.3.2"}}))
        loaded = reach.loaded_index_modules(ws)

    errors = _check_versions(actual_fmt, actual_sources, EXPECTED_FORMAT, EXPECTED_DIGESTS, loaded, VERSION_EXEMPTIONS)
    assert not errors, "\n".join(errors)

    # Self-test 1: mutating a file in each group fails and offers both ways out.
    for group in ("extractors", "resolution", "stock_catalogue"):
        first_file = sorted(actual_sources[group])[0]
        mutated = {g: dict(files) for g, files in actual_sources.items()}
        mutated[group][first_file] = "0" * 64
        found = _check_versions(actual_fmt, mutated, EXPECTED_FORMAT, EXPECTED_DIGESTS, loaded, VERSION_EXEMPTIONS)
        assert found and f"{group}: {first_file}" in found[0] and "--print-digests" in found[0], f"version guard missed {group}: {found}"

    # Self-test 2: an unlisted loaded module fails and is named.
    extra = loaded | {"crt-ep/crt_ep/infrastructure/index/unlisted_probe.py"}
    unlisted_err = _check_versions(actual_fmt, actual_sources, EXPECTED_FORMAT, EXPECTED_DIGESTS, extra, VERSION_EXEMPTIONS)
    assert unlisted_err and "unlisted_probe.py" in unlisted_err[0], f"version guard missed unlisted module: {unlisted_err}"
    print("ok test_version_guard")


# ---------- stops and concurrency (point 5 & items 10-13) ----------

def _compare(ws: Path, worker: reach.RefWorker, step: str = "") -> list[tuple[str, str]]:
    inc = reach.read_store(reach.store_path(ws), ws)
    ref = worker.rebuild(ws)["snapshot"]
    return O.compare_snapshots(inc, ref, check_marks=True, step=step)


def _snap_multisets(snap: dict) -> tuple[dict[str, Counter], dict[str, dict[str, str]]]:
    """Compare snapshot tables as row multisets PLUS what each package says of itself."""
    tables = {t: Counter(tuple(r) for r in snap[t]) for t in reach.TABLES}
    return tables, snap["marks"]


def stop_mid_write(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """Refresh killed at EVERY write boundary (including before commit) + real `os._exit` child kill; store stays whole."""
    findings: list[tuple[str, str]] = []
    # 1. In-process crash at every write boundary inside `save_package` using dedicated InjectedStopError.
    for idx, boundary in enumerate(reach.SAVE_WRITE_BOUNDARIES):
        ws = W.build_small_workspace(root / f"mid_write_{idx}")
        reach.refresh_workspace(ws)
        before = reach.read_store(reach.store_path(ws), ws)
        W.create_object(ws / "packages" / "UsrBase", "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
        crashed = False
        ctx_mgr = reach.patch_mid_write_crash(boundary) if inject else nullcontext({"fired": 0})
        with ctx_mgr as state:
            try:
                reach.refresh_workspace(ws)
            except reach.InjectedStopError:
                crashed = True
        assert crashed and state["fired"] == 1, f"mid-write crash did not fire at boundary {boundary!r}"
        mid = reach.read_store(reach.store_path(ws), ws)
        findings.extend(O.check_store_consistency(mid, "mid", step=f"after_crash_{idx}"))
        if _snap_multisets(mid) != _snap_multisets(before):
            findings.append(("hand", f"after_crash_{idx} ({boundary}): rolled-back store differs from pre-write state"))
        reach.refresh_workspace(ws)
        findings.extend(_compare(ws, worker, f"after_recovery_{idx}"))

    # 2. Real OS-level child kill (`os._exit(99)`) right before commit inside `save_package`.
    ws_kill = W.build_small_workspace(root / "mid_write_os_exit")
    reach.refresh_workspace(ws_kill)
    before_kill = reach.read_store(reach.store_path(ws_kill), ws_kill)
    W.create_object(ws_kill / "packages" / "UsrBase", "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
    kill_res = reach.run_killed_mid_write(ws_kill, "before_commit", inject=inject)
    assert kill_res["reached"] and kill_res["returncode"] == 99, f"child kill did not reach before_commit and exit 99: {kill_res}"
    mid_kill = reach.read_store(reach.store_path(ws_kill), ws_kill)
    findings.extend(O.check_store_consistency(mid_kill, "mid_kill", step="after_os_exit"))
    if _snap_multisets(mid_kill) != _snap_multisets(before_kill):
        findings.append(("hand", "after_os_exit: uncommitted WAL frames leaked or tore pre-write state"))
    reach.refresh_workspace(ws_kill)
    findings.extend(_compare(ws_kill, worker, "after_os_exit_recovery"))
    return findings


def stop_between_packages(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """Refresh killed between saving two packages via InjectedStopError; next refresh equals rebuild."""
    ws = W.build_small_workspace(root / "between_pkgs")
    reach.refresh_workspace(ws)
    W.create_object(ws / "packages" / "UsrBase", "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
    W.write_text_raw(ws / "packages" / "UsrNext" / "Files" / "cs" / "UsrLate.cs", "namespace Usr { public class UsrLateType { public int Go() { return 1; } } }\n")
    crashed = False
    ctx_mgr = reach.patch_between_packages_crash(after_saves=1) if inject else nullcontext({"saves": 0, "crashed": False})
    with ctx_mgr as state:
        try:
            reach.refresh_workspace(ws)
        except reach.InjectedStopError:
            crashed = True
    assert crashed and state["saves"] == 1 and state["crashed"], f"between-packages crash did not fire cleanly: {state}"
    reach.refresh_workspace(ws)
    return _compare(ws, worker, "after_recovery")


def stop_store_locked(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """Store locked on write; prove main store save was refused, then after lock clears next refresh equals rebuild."""
    ws = W.build_small_workspace(root / "locked")
    reach.refresh_workspace(ws)
    W.create_object(ws / "packages" / "UsrBase", "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
    W.write_text_raw(ws / "packages" / "UsrNext" / "Files" / "cs" / "UsrLate.cs", "namespace Usr { public class UsrLateType { public int Go() { return 1; } } }\n")
    W.sub_raw(ws / "packages" / "UsrThird" / "Files" / "cs" / "UsrThirdReader.cs", "return new", "return  new")
    ctx_mgr = reach.patch_save_locked(reach.store_path(ws), "database is locked") if inject else nullcontext({"refused": 0})
    with ctx_mgr as state:
        res = reach.refresh_workspace(ws)
    assert state["refused"] >= 1 and res.get("stale"), f"main store save was not refused: state={state} res={res}"
    reach.refresh_workspace(ws)
    return _compare(ws, worker, "after_recovery")


def stop_store_readonly(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """Store file is read-only; prove main store write was refused, then after permission returns next refresh equals rebuild."""
    ws = W.build_small_workspace(root / "readonly")
    reach.refresh_workspace(ws)
    db = reach.store_path(ws)
    reach.checkpoint(db)
    W.create_object(ws / "packages" / "UsrBase", "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
    W.write_text_raw(ws / "packages" / "UsrNext" / "Files" / "cs" / "UsrLate.cs", "namespace Usr { public class UsrLateType { public int Go() { return 1; } } }\n")
    W.sub_raw(ws / "packages" / "UsrThird" / "Files" / "cs" / "UsrThirdReader.cs", "return new", "return  new")
    if inject:
        if os.name == "nt" or os.geteuid():
            os.chmod(db, stat.S_IREAD)
            try:
                res = reach.refresh_workspace(ws)
            finally:
                os.chmod(db, stat.S_IREAD | stat.S_IWRITE)
        else:
            with reach.patch_save_locked(db, "attempt to write a readonly database"):
                res = reach.refresh_workspace(ws)
    else:
        res = reach.refresh_workspace(ws)
    assert res.get("stale"), f"read-only store did not refuse write: {res}"
    reach.refresh_workspace(ws)
    return _compare(ws, worker, "after_recovery")


def stop_locked_save_unchanged_pkg_m13(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """M13: save refused as locked while another package is unchanged; then same PackageIndex retried."""
    findings: list[tuple[str, str]] = []
    ws1 = W.build_small_workspace(root / "m13_scratch")
    reach.refresh_workspace(ws1)
    W.create_binding(ws1 / "packages" / "UsrBase", "UsrM13Bind", "UsrStatus")
    ctx1 = reach.patch_save_locked(reach.store_path(ws1), "database is locked") if inject else nullcontext({"refused": 0})
    with ctx1 as state1:
        try:
            reach.refresh_workspace(ws1)
        except Exception as exc:  # noqa: BLE001 - capture M13 ProgrammingError
            findings.append(("stop", f"scratch_fallback: raised {type(exc).__name__}: {exc}"))
    assert state1["refused"] >= 1, f"M13 scratch save was not refused: {state1}"
    reach.refresh_workspace(ws1)
    findings.extend(_compare(ws1, worker, "scratch_recovery"))

    ws2 = W.build_small_workspace(root / "m13_retry")
    reach.refresh_workspace(ws2)
    handle = reach.open_package_handle(ws2 / "packages" / "UsrBase")
    W.create_binding(ws2 / "packages" / "UsrBase", "UsrM13Bind", "UsrStatus")
    ctx2 = reach.patch_save_locked(reach.store_path(ws2), "database is locked") if inject else nullcontext({"refused": 0})
    with ctx2 as state2:
        try:
            handle.refresh()
        except Exception:  # noqa: BLE001 - expected OperationalError on locked save
            pass
    assert state2["refused"] >= 1, f"M13 retry save was not refused: {state2}"
    handle.refresh()
    findings.extend(_compare(ws2, worker, "same_object_retry"))
    return findings


def stop_edited_before_the_last_save_m12(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """M12: the object changes again and its package is refreshed alone, before the last package of the first refresh is saved."""
    ws = W.build_small_workspace(root / "m12")
    reach.refresh_workspace(ws)
    W.change_uid(ws / "packages" / "UsrBase", "UsrStatus", W.uid("m12:uid1"))

    def edit_again() -> None:
        W.change_uid(ws / "packages" / "UsrBase", "UsrStatus", W.uid("m12:uid2"))
        reach.refresh_workspace(ws / "packages" / "UsrBase")

    ctx_mgr = reach.patch_before("save", edit_again, lambda package, *given: package == "UsrThird") if inject else nullcontext({"fired": 0})
    with ctx_mgr as state:
        reach.refresh_workspace(ws)
    assert state["fired"] == 1, f"M12 edit before the last save did not fire: {state}"
    reach.refresh_workspace(ws)
    return _compare(ws, worker, "after_ack")


def stop_file_changed_while_read(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """A file changes on disk between the ref scan and item extraction; prove mutation occurred, then next refresh equals rebuild."""
    ws = W.build_small_workspace(root / "during_read")
    reach.refresh_workspace(ws)
    reader = ws / "packages" / "UsrThird" / "Files" / "cs" / "UsrThirdReader.cs"
    W.sub_raw(reader, "return new UsrHelperA", "// v1\n\t\t\treturn new UsrHelperA")
    before_bytes = reader.read_bytes()
    mutated = {"done": False}

    def mutate_mid_read() -> None:
        assert b"// v1" in reader.read_bytes()
        W.sub_raw(reader, "// v1", '// v2\n\t\t\tvar extra = new Select(uc).Column("UsrCode").From("UsrOrder") as Select;')
        mutated["done"] = True

    ctx_mgr = reach.patch_on_build_item("Files/cs/UsrThirdReader.cs", mutate_mid_read) if inject else nullcontext({"fired": 0})
    with ctx_mgr as state:
        reach.refresh_workspace(ws)
    assert state["fired"] == 1 and mutated["done"] and reader.read_bytes() != before_bytes, (
        f"mid-read file mutation did not occur between reads: state={state} mutated={mutated}"
    )
    # Verify the first refresh recorded the pre-mutation file size (proving scan happened before mutation).
    mid_snap = reach.read_store(reach.store_path(ws), ws)
    stored_sizes = [r[3] for r in mid_snap["files"] if r[0] == "UsrThird" and r[2] == "Files/cs/UsrThirdReader.cs"]
    assert stored_sizes == [len(before_bytes)], f"expected pre-mutation size {len(before_bytes)}, got {stored_sizes}"

    reach.refresh_workspace(ws)
    return _compare(ws, worker, "after_next_refresh")


def stop_two_refreshes_two_processes(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """Two refreshes in two OS processes both reach INSIDE refresh before either proceeds; afterwards equals rebuild."""
    ws = W.build_small_workspace(root / "two_procs")
    reach.refresh_workspace(ws)
    W.create_object(ws / "packages" / "UsrBase", "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
    W.write_text_raw(ws / "packages" / "UsrNext" / "Files" / "cs" / "UsrLate.cs", "namespace Usr { public class UsrLateType { public int Go() { return 1; } } }\n")
    p1, inside1 = reach.spawn_barrier_refresh(ws, inject=inject)
    p2, inside2 = reach.spawn_barrier_refresh(ws, inject=inject)
    try:
        assert inside1 and inside2, f"both processes must pause inside refresh before release: inside1={inside1} inside2={inside2}"
        for proc in (p1, p2):
            assert proc.stdin is not None
            proc.stdin.write("go\n")
            proc.stdin.flush()
    finally:
        for proc in (p1, p2):
            if proc.poll() is None and proc.stdin is not None:
                try:
                    proc.stdin.write("go\n")
                    proc.stdin.flush()
                except OSError:
                    pass
    findings: list[tuple[str, str]] = []
    for idx, proc in enumerate((p1, p2), start=1):
        out, err = proc.communicate(timeout=30)
        if proc.returncode != 0:
            findings.append(("stop", f"proc{idx}: exited {proc.returncode}: {err.strip()}"))
        else:
            res = json.loads(out.strip())
            if not res.get("ok"):
                findings.append(("stop", f"proc{idx}: {res.get('error')}"))
    reach.refresh_workspace(ws)
    findings.extend(_compare(ws, worker, "after_two_procs"))
    return findings


def stop_four_processes_make_one_new_store(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """Four OS processes come to the first save of one folder without a store and go on at one moment, several times over: each waits for the others, and none has to
    answer from a store of its own."""
    findings: list[tuple[str, str]] = []
    for turn in range(6):
        ws = W.build_small_workspace(root / f"new_store_{turn}")
        found = [reach.spawn_barrier_refresh(ws, inject=inject) for _ in range(4)]
        for proc, _ in found:
            if inject:
                proc.stdin.write("go\n")
                proc.stdin.flush()
        for at, (proc, _) in enumerate(found):
            out, err = proc.communicate(timeout=60)
            said = json.loads(out.strip() or "{}")
            if proc.returncode or not said.get("ok") or said.get("stale"):
                findings.append(("stop", f"turn {turn}, process {at}: {said.get('stale') or said.get('error') or err.strip()[-200:]}"))
        assert all(inside for _, inside in found), "the four did not come to the first save together"
        reach.refresh_workspace(ws)
        findings.extend(_compare(ws, worker, f"after_turn_{turn}"))
    return findings


def stop_two_readers_during_refresh(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """Two readers read in one transaction while writer pauses at EVERY write boundary (including before commit);
    both readers must complete while paused and neither sees a package half written."""
    findings: list[tuple[str, str]] = []
    boundaries = reach.SAVE_WRITE_BOUNDARIES if inject else ("before_commit",)
    for idx, boundary in enumerate(boundaries):
        ws = W.build_small_workspace(root / f"two_readers_{idx}")
        reach.refresh_workspace(ws)
        before = reach.read_store(reach.store_path(ws), ws)
        before_ms = _snap_multisets(before)

        W.create_object(ws / "packages" / "UsrBase", "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
        started = threading.Event()
        release = threading.Event()
        writer_err: list[Exception] = []
        pause_state: dict = {"fired": 0, "released": False}

        def writer() -> None:
            try:
                ctx_mgr = reach.patch_mid_write_pause(boundary, started, release) if inject else nullcontext({"fired": 0, "released": False})
                with ctx_mgr as st:
                    reach.refresh_workspace(ws)
                pause_state.update(st)
            except Exception as exc:  # noqa: BLE001
                writer_err.append(exc)
                started.set()

        wt = threading.Thread(target=writer)
        wt.start()
        try:
            assert started.wait(timeout=10), f"writer did not reach pause boundary {boundary!r}"

            reader_snaps: list[tuple[int, dict]] = []
            reader_errs: list[str] = []
            rlock = threading.Lock()
            rbarrier = threading.Barrier(2)

            def reader(rid: int) -> None:
                try:
                    rbarrier.wait(timeout=10)
                    snap = reach.read_store(reach.store_path(ws), ws)
                    with rlock:
                        reader_snaps.append((rid, snap))
                except Exception as exc:  # noqa: BLE001
                    with rlock:
                        reader_errs.append(f"reader{rid}: {type(exc).__name__}: {exc}")

            r1 = threading.Thread(target=reader, args=(1,))
            r2 = threading.Thread(target=reader, args=(2,))
            r1.start()
            r2.start()
            r1.join(timeout=15)
            r2.join(timeout=15)
            assert not r1.is_alive() and not r2.is_alive(), f"reader thread did not finish at boundary {boundary!r}"
        finally:
            release.set()
            wt.join(timeout=15)
        assert not wt.is_alive(), f"writer thread did not finish at boundary {boundary!r}"
        assert not writer_err, writer_err
        assert pause_state["fired"] == 1 and pause_state["released"], f"writer pause did not complete cleanly at {boundary!r}: {pause_state}"
        assert not reader_errs, f"reader errors at {boundary!r}: {reader_errs}"
        assert len(reader_snaps) == 2, f"expected 2 completed reads while paused at {boundary!r}, got {len(reader_snaps)}"

        for rid, snap in sorted(reader_snaps):
            findings.extend(O.check_store_consistency(snap, f"reader{rid}", step=f"during_write_{idx}"))
            if _snap_multisets(snap) != before_ms:
                findings.append(("hand", f"during_write_{idx} ({boundary}): reader{rid} saw uncommitted or half-written package state"))

        findings.extend(_compare(ws, worker, f"after_commit_{idx}"))
    return findings


class _Passing:
    """A file with a type that a reader of `UsrThird` names, there only while another process refreshes."""

    def __init__(self, ws: Path, asked: str = ""):
        self.path, self.asked = ws / "packages" / "UsrNext" / "Files" / "cs" / "UsrLate.cs", ws / "packages" / asked if asked else ws

    def __call__(self) -> None:
        W.write_text_raw(self.path, "namespace Usr { public class UsrLateType { public int Go() { return 1; } } }\n")
        reach.cli_call({"op": "refresh_workspace", "workspace": str(self.asked)})
        self.path.unlink()


def _work_for_third(ws: Path, text: str) -> None:
    W.write_text_raw(ws / "packages" / "UsrThird" / "Files" / "cs" / "UsrExtra.cs", f"// {text}\n")


def stop_another_process_saves_while_the_plan_is_made(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """The plan and the rows that are kept are of one state of the store, though another process saves between any two questions about the package: else a
    reference to a file that is gone stays, and the package says that it is in line."""
    findings: list[tuple[str, str]] = []
    for question in ("files", "made_from", "entries"):
        ws = W.build_small_workspace(root / f"plan_{question}")
        reach.refresh_workspace(ws)
        _work_for_third(ws, "one")
        ctx_mgr = reach.patch_before(question, _Passing(ws, "UsrThird"), lambda package: package == "UsrThird") if inject else nullcontext({"fired": 0})
        with ctx_mgr as state:
            reach.refresh_workspace(ws)
        assert state["fired"] == 1, f"the other process did not save before {question}"
        findings.extend(_compare(ws, worker, f"before_{question}"))
    return findings


def stop_the_store_appears_while_the_plan_is_made(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """There was none when the reading of the first package began. Another process makes it, without the last file, and saves once more before the rows are taken."""
    ws = W.build_small_workspace(root / "appears")
    code = ws / "packages" / "UsrBase" / "Files" / "cs"
    W.write_text_raw(code / "UsrEarly.cs", "namespace Usr { public class UsrEarly { UsrLateType late; } }\n")
    W.write_text_raw(code / "UsrExtra.cs", "// one\n")
    heads, late, passing = [], [], _Passing(ws, "UsrBase")

    def is_inside(package: str) -> bool:  # the first head is asked before the look, the second one in the reading
        heads.append(package)
        return heads.count("UsrBase") == 2

    def appear() -> None:
        (code / "UsrExtra.cs").rename(ws / "extra.tmp")
        reach.cli_call({"op": "refresh_workspace", "workspace": str(ws)})
        (ws / "extra.tmp").rename(code / "UsrExtra.cs")

    def once_more(*_given) -> bool:
        if not late:
            late.append(passing())
        return False

    if inject:
        with reach.patch_before("head", appear, is_inside) as state, reach.patch_before("entries", passing, once_more), reach.patch_before("save", passing, once_more):
            reach.refresh_workspace(ws)
        assert state["fired"] == 1 and late, "the store did not appear"
    else:
        reach.refresh_workspace(ws)
    return _compare(ws, worker, "appeared") if inject else [("stop", "the store did not appear")]


def stop_another_process_saves_before_this_one(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """An older save goes over a newer one, of the package that changed or of the one that names it. It says of which look it is, so the next call makes it right."""
    findings: list[tuple[str, str]] = []
    for owner in ("UsrNext", "UsrThird"):
        ws = W.build_small_workspace(root / f"older_{owner}")
        reach.refresh_workspace(ws)
        _work_for_third(ws, "one")
        W.write_text_raw(ws / "packages" / "UsrNext" / "Files" / "cs" / "UsrLate.cs", "namespace Usr\n{\n\tpublic class UsrOtherType { }\n}\n")

        def newer() -> None:
            W.sub_raw(ws / "packages" / "UsrNext" / "Files" / "cs" / "UsrLate.cs", "UsrOtherType", "UsrLateType")
            reach.cli_call({"op": "refresh_workspace", "workspace": str(ws)})

        ctx_mgr = reach.patch_before("save", newer, lambda package, *given: package == owner) if inject else nullcontext({"fired": 0})
        with ctx_mgr as state:
            reach.refresh_workspace(ws)
        assert state["fired"] == 1, f"the other process did not save before {owner}"
        reach.refresh_workspace(ws)
        findings.extend(_compare(ws, worker, f"after_{owner}"))
    return findings


def stop_rows_are_replaced_before_they_are_confirmed(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """The rows of all packages stand, for a loose file changed. Before that is written down another process saves rows of another moment: they are not confirmed."""
    ws = W.build_small_workspace(root / "confirmed")
    reach.refresh_workspace(ws)
    W.write_text_raw(ws / "packages" / "loose.txt", "x")
    ctx_mgr = reach.patch_before("confirm", _Passing(ws)) if inject else nullcontext({"fired": 0})
    with ctx_mgr as state:
        reach.refresh_workspace(ws)
    assert state["fired"] == 1, "the rows were not replaced"
    reach.refresh_workspace(ws)
    return _compare(ws, worker, "after_confirm")


def stop_a_question_is_answered_from_one_state(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """Between the first and the second statement of a question another process forgets the package it is about, or saves it otherwise; or right before the first one
    about its items it gives the package another name and the object that is asked for. The answer is that of before."""
    findings: list[tuple[str, str]] = []
    for change, statement in (("goes", "bindings"), ("changes", "bindings"), ("is_renamed", "named")):
        ws = W.build_small_workspace(root / f"question_{change}")
        guest = W.create_package(ws, "UsrGuest")
        if change != "is_renamed":
            W.create_object(guest, "UsrVisit", "Visit", columns=[("UsrCode", W.SHORT_TEXT_UID)])
            W.create_binding(guest, "UsrVisitRows", "UsrVisit")
        reach.refresh_workspace(ws)
        before = reach.find_schema(ws, "UsrVisit")
        assert ("UsrVisitRows" in before) == (change != "is_renamed")

        def other() -> None:
            if change == "goes":
                shutil.rmtree(guest)
            elif change == "is_renamed":
                W.set_pkg_descriptor(guest, Name="UsrOther")
                W.create_object(guest, "UsrVisit", "Visit")
            else:
                shutil.rmtree(guest / "Data")
                W.sub_raw(guest / "Schemas" / "UsrVisit" / "metadata.json", '"UsrCode"', '"UsrOther"')
            reach.cli_call({"op": "refresh_workspace", "workspace": str(ws)})

        ctx_mgr = reach.patch_before(statement, other) if inject else nullcontext({"fired": 0})
        with ctx_mgr as state:
            answer = reach.find_schema(ws, "UsrVisit")
        assert state["fired"] == 1, "the other process did not come between"
        if answer != before:
            findings.append(("stop", f"{change}: the answer is of two states: {answer}"))
        if reach.find_schema(ws, "UsrVisit") == before:
            findings.append(("stop", f"{change}: the next question does not see it"))
        findings.extend(_compare(ws, worker, f"after_{change}"))
    return findings


def stop_a_head_goes_with_its_rows(root: Path, worker: reach.RefWorker, *, inject: bool = True) -> list[tuple[str, str]]:
    """Rows this call did not make are taken for the spare store, and for a call that wants them all. Another process saves them right before that: the head that comes
    with them is of the same save."""
    findings: list[tuple[str, str]] = []
    for form in ("spare", "whole"):
        ws = W.build_small_workspace(root / f"head_{form}")
        reach.refresh_workspace(ws)
        if form == "spare":
            W.write_text_raw(ws / "packages" / "UsrBase" / "Files" / "cs" / "UsrExtra.cs", "// one\n")
        refuses = reach.patch_save_locked(reach.store_path(ws)) if form == "spare" else nullcontext()
        comes = reach.patch_before("entries", _Passing(ws), lambda package: package == "UsrThird") if inject else nullcontext({"fired": 0})
        with refuses, comes as state:
            taken = reach.rows_taken(ws, "UsrThird", whole=form == "whole")
        assert state["fired"] == 1 and taken["is_spare"] == (form == "spare"), f"the other process did not save before the rows were taken: {state} {taken}"
        if ("Files/cs/UsrLate.cs" in taken["refs"]) != taken["has_other_names"]:
            findings.append(("stop", f"{form}: the head is of another save than its rows"))
        reach.refresh_workspace(ws)
        findings.extend(_compare(ws, worker, f"after_{form}"))
    return findings


STOP_SCENARIOS = [
    stop_mid_write,
    stop_between_packages,
    stop_store_locked,
    stop_store_readonly,
    stop_locked_save_unchanged_pkg_m13,
    stop_edited_before_the_last_save_m12,
    stop_file_changed_while_read,
    stop_two_refreshes_two_processes,
    stop_four_processes_make_one_new_store,
    stop_two_readers_during_refresh,
    stop_another_process_saves_while_the_plan_is_made,
    stop_the_store_appears_while_the_plan_is_made,
    stop_another_process_saves_before_this_one,
    stop_rows_are_replaced_before_they_are_confirmed,
    stop_a_question_is_answered_from_one_state,
    stop_a_head_goes_with_its_rows,
]


def run_stops() -> tuple[Counter[tuple[str, str, str, str]], float]:
    """Run all stop and concurrency scenarios against one persistent reference worker."""
    started = time.perf_counter()
    actual: Counter[tuple[str, str, str, str]] = Counter()
    with tempfile.TemporaryDirectory(prefix="crt-ep-stops-", ignore_cleanup_errors=True) as td:
        root = Path(td)
        with reach.RefWorker() as worker:
            for fn in STOP_SCENARIOS:
                for table, fact in fn(root, worker):
                    actual[(fn.__name__, "server", table, fact)] += 1
        gc.collect()
    return actual, time.perf_counter() - started


def _expand_stop_known() -> tuple[Counter[tuple[str, str, str, str]], Counter[str]]:
    expected: Counter[tuple[str, str, str, str]] = Counter()
    by_cause: Counter[str] = Counter()
    for scenario, proc, table, fact, card, cause in K.STOP_KNOWN:
        procs = O._validate_proc(proc, "STOP_KNOWN")  # noqa: SLF001 - shared mode validator
        if cause != "?":
            assert cause in K.CAUSES, f"unknown cause {cause!r} in STOP_KNOWN"
            assert card == K.CAUSES[cause][0], f"card mismatch for {cause!r}: {card!r} != {K.CAUSES[cause][0]!r}"
        for p in procs:
            key = (scenario, p, table, fact)
            assert key not in expected, f"duplicate declaration in STOP_KNOWN: {key!r}"
            expected[key] += 1
            by_cause[cause] += 1
    return expected, by_cause


def verify_stop_counterproofs() -> None:
    """Item 13: switch off each stop's injection one by one and prove that the stop test fails."""
    expected, _ = _expand_stop_known()
    with tempfile.TemporaryDirectory(prefix="crt-ep-cproof-", ignore_cleanup_errors=True) as td:
        root = Path(td)
        with reach.RefWorker() as worker:
            for fn in STOP_SCENARIOS:
                sc_expected = Counter({k: v for k, v in expected.items() if k[0] == fn.__name__})
                failed_reason = ""
                try:
                    got = Counter((fn.__name__, "server", tbl, fact) for tbl, fact in fn(root / fn.__name__, worker, inject=False))
                    if got != sc_expected:
                        failed_reason = f"known mismatch (got={sum(got.values())}, expected={sum(sc_expected.values())})"
                except AssertionError as exc:
                    failed_reason = f"AssertionError: {exc}"
                assert failed_reason, f"counter-proof FAILED: {fn.__name__} passed with inject=False!"
                print(f"  counter-proof ok {fn.__name__}: {failed_reason[:110]}")
        gc.collect()
    print(f"ok verify_stop_counterproofs ({len(STOP_SCENARIOS)}/{len(STOP_SCENARIOS)} stops failed without injection)")


def test_index_stops() -> None:
    actual, elapsed = run_stops()
    expected, by_cause = _expand_stop_known()
    unexpected = actual - expected
    resolved = expected - actual
    lines = []
    if unexpected:
        lines.append(f"unexpected stop findings ({sum(unexpected.values())}):")
        for (sc, proc, table, fact), count in sorted(unexpected.items()):
            lines.append(f"  + {sc} [{proc}] {table}: {fact}" + (f" (x{count})" if count > 1 else ""))
    if resolved:
        lines.append(f"known stop entries that no longer appear ({sum(resolved.values())}):")
        for (sc, proc, table, fact), count in sorted(resolved.items()):
            lines.append(f"  - {sc} [{proc}] {table}: {fact}" + (f" (x{count})" if count > 1 else ""))
    assert not lines, "\n".join(lines)
    summary = ", ".join(f"{cause}={n}" for cause, n in sorted(by_cause.items()))
    print(f"ok test_index_stops ({len(STOP_SCENARIOS)} stops, {sum(actual.values())} known facts, {elapsed:.1f}s)")
    if summary:
        print(f"  causes: {summary}")


if __name__ == "__main__":
    if "--print-digests" in sys.argv:
        print_digests()
    elif "--counterproofs" in sys.argv:
        verify_stop_counterproofs()
    elif "--dump" in sys.argv:
        actual, elapsed = run_stops()
        print(f"# stops elapsed: {elapsed:.1f}s, facts: {sum(actual.values())}")
        for (sc, proc, tbl, fact), cnt in sorted(actual.items()):
            for _ in range(cnt):
                print(f"    ({sc!r}, {proc!r}, {tbl!r}, {fact!r}, '?', '?'),")
    else:
        test_version_guard()
        test_index_stops()
