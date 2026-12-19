"""Shared mesh probes for character motion tests."""
from numba import njit
import numpy as np

# //#GPT: compare the inner arm against the skinned flank, pelvis and thigh in the moving chest frame.
@njit
def raycast(P,T,s):
    res=np.full(len(P),.15)
    lower=-.08
    bins=np.empty((205,len(P)),dtype=np.int32)
    count=np.zeros(205,dtype=np.int32)
    for i in range(len(P)):
        k=int((P[i,1]-lower)*100)
        if 0<=k<205:
            bins[k,count[k]]=i; count[k]+=1
    for A,B,C in T:
        if (A[0]+B[0]+C[0])*s<=0:continue
        yl=min(A[1],B[1],C[1]); yh=max(A[1],B[1],C[1])
        zl=min(A[2],B[2],C[2]); zh=max(A[2],B[2],C[2])
        by=B[1]-A[1]; bz=B[2]-A[2]; cy=C[1]-A[1]; cz=C[2]-A[2]
        det=by*cz-bz*cy
        if abs(det)<1e-14:continue
        for k in range(max(0,int((yl-lower)*100)),min(205,int((yh-lower)*100)+1)):
            for h in range(count[k]):
                i=bins[k,h]
                if not (yl<=P[i,1]<=yh and zl<=P[i,2]<=zh):continue
                Y=P[i,1]-A[1];Z=P[i,2]-A[2]
                u=(Y*cz-Z*cy)/det;w=(by*Z-bz*Y)/det
                if u>=0 and w>=0 and u+w<=1:
                    res[i]=min(res[i],s*(P[i,0]-A[0]-u*(B[0]-A[0])-w*(C[0]-A[0])))
    return res

@njit
def skin(P,M,J,W,I):
 pts=np.zeros((len(I),3))
 for k in range(len(I)):
  u=I[k]
  for j in range(4):
   weight=W[u,j]
   if weight==0: continue
   h=J[u,j]
   for l in range(3):
    pts[k,l]+=weight*(M[h,l,0]*P[u,0]+M[h,l,1]*P[u,1]+M[h,l,2]*P[u,2]+M[h,l,3])
 return pts

