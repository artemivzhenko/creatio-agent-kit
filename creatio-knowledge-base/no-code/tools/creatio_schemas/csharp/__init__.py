# frozen: ported to crt_ep/domain/csharp/outline.py, crt_ep/infrastructure/files/csharp.py on 2026-12-25
"""C# by signatures: `CSharpSource` reads one .cs file (a source code schema's or one under Files/cs)."""

from .source import CSharpSource, csharp_files

__all__ = ["CSharpSource", "csharp_files"]
