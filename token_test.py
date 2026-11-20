
import tiktoken

encoding = tiktoken.get_encoding("cl100k_base")

def count_tokens(text):
    return len(encoding.encode(text))

original = """
TradeLoom is an AI-powered document verification platform.
It extracts financial information from trade documents.
It verifies invoices, dates, amounts, and document consistency.
"""

optimized = """
TradeLoom verifies trade documents, extracting and checking
financial amounts, dates, and document consistency.
"""

before = count_tokens(original)
after = count_tokens(optimized)

reduction = ((before - after) / before * 100) if before else 0

print("\n====== CONTEXTFORGE BENCHMARK ======")
print(f"Original tokens:  {before}")
print(f"Optimized tokens: {after}")
print(f"Tokens saved:     {before - after}")
print(f"Reduction:        {reduction:.2f}%")
print("====================================")
