import torch
from torch import nn
class ChemNet(nn.Module):
 def __init__(self,nx,ns,width=128,blocks=2):
  super().__init__();self.input=nn.Linear(nx,width);self.blocks=nn.ModuleList([nn.ModuleList([nn.Linear(width,width),nn.Linear(width,width)]) for _ in range(blocks)]);self.output=nn.Linear(width,ns)
 def forward(self,x):
  x=torch.relu(self.input(x))
  for a,b in self.blocks:x=torch.relu(x+b(torch.relu(a(x))))
  return self.output(x)
 def ordered_layers(self):return [self.input]+[v for block in self.blocks for v in block]+[self.output]
