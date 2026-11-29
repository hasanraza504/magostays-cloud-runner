"""The release asset name of one shard's build cache. The client computes the same name."""
import hashlib
import sys

repo, recipe, args, platform, shard, total = sys.argv[1:7]
argh = hashlib.sha256(args.encode()).hexdigest()[:8]
print(f"{repo.replace('/', '_')}--{recipe}--{argh}--{platform}--s{shard}of{total}.tgz.age")
