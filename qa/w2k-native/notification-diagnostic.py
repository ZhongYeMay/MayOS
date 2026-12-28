"""QA13 diagnostic-only branch: no screenshot/crop retention under any context."""
def collect(*args, **kwargs):
    return False

if __name__ == "__main__":
    print("false")
