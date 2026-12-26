import sys; sys.path[:0]=['/root/dr','/root/au']
import tabs6,cellfmt as C,collections,rd
M='/root/m/asm/build/merge'
T=tabs6.objects(M,('builds_wood','builds_cap','objects','fences','mil_fences','structs')); F=tabs6.files(M)
import os
G={'.'.join(f.split('.')[:2]):'/root/tr/all/'+f for f in os.listdir('/root/tr/all')}
if __name__=='__main__':
  for c in ('/root/au/A/MgH2','/root/au/J/MgG5','pge2_peschanoe_s'):
    o=C.read_objects(rd.P(c,'obj_quads')); k=collections.Counter(a[1] for a in o)
    print(c,len(o),len(k),'no row',[n for n in k if n not in T][:10])
    print(collections.Counter((T[a[1]].get('surf_place'),T[a[1]].get('only_pitch'),T[a[1]].get('abs_hei')) for a in o if a[1] in T))
    miss=collections.Counter(); [miss.update({a[1]:1}) for a in o if T.get(a[1],{}).get('mesh',a[1])+'.mesh' not in F and T.get(a[1],{}).get('mesh',a[1])+'.mesh' not in G]
    print('no mesh',miss.most_common(15)); print(k.most_common(25))
