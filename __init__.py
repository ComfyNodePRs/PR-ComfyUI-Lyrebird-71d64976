"""ComfyUI-Lyrebird: voice cleanup and voice effects nodes.

The nodes use the comfy_api IO schema, so they register through the V3
`comfy_entrypoint`. Importing lyrebird.api attaches the panel's HTTP routes.
"""
import os
import sys

# ComfyUI loads this __init__.py via importlib.util.spec_from_file_location,
# which does NOT add the custom-node directory to sys.path.
_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

import lyrebird.api  # noqa: F401, E402

WEB_DIRECTORY = "./web"

# comfy_api only exists inside ComfyUI; guarded so tests can import the package root.
try:
    from comfy_api.latest import ComfyExtension, IO  # noqa: E402
except ModuleNotFoundError:
    ComfyExtension = None
else:
    from lyrebird.nodes import LyrebirdVoiceCleanup, LyrebirdVoiceFX  # noqa: E402

    class LyrebirdExtension(ComfyExtension):
        async def get_node_list(self) -> list[type[IO.ComfyNode]]:
            return [LyrebirdVoiceCleanup, LyrebirdVoiceFX]

    async def comfy_entrypoint() -> LyrebirdExtension:
        return LyrebirdExtension()
