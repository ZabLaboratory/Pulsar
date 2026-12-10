import argparse,pathlib,re
parser=argparse.ArgumentParser();parser.add_argument('--folder',type=pathlib.Path);args=parser.parse_args()
root=pathlib.Path(__file__).resolve().parents[2]
folder=args.folder or root/'build/display144'
for stem in ('obs','obs-frontend-api'):
    text=(folder/(stem+'.exports.txt')).read_text(encoding='utf-8-sig',errors='replace')
    names=re.findall(r'^\s+\d+\s+[0-9A-Fa-f]+\s+[0-9A-Fa-f]+\s+(\S+)',text,re.M)
    assert len(names)>10,(stem,'No exports parsed')
    (folder/(stem+'.def')).write_text('LIBRARY '+stem+'.dll\nEXPORTS\n'+'\n'.join(names)+'\n',encoding='ascii')
    print(stem,len(names),'exports')
