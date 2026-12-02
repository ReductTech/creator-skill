import './image-rebuild.css';
export function ImageRebuild(){return <div className="image-rebuild"><svg role="img" aria-label="Feature pipeline reconstructed from a PNG" viewBox="0 0 640 270" xmlns="http://www.w3.org/2000/svg">
<rect x="20" y="20" width="600" height="225" fill="white" stroke="rgb(89,107,122)"/>
<text x="42" y="52" fontSize="18">Feature pipeline</text>
{[['Input',40],['Encoder',240],['Output',440]].map(([name,x])=><g key={String(name)}><rect x={Number(x)} y="95" width="140" height="60" fill="rgb(224,242,250)" stroke="rgb(26,97,128)" strokeWidth="1.5"/><text x={Number(x)+42} y="130" fontSize="16">{name}</text></g>)}
{[180,380].map(x=><g key={x} stroke="rgb(26,97,128)" fill="none" strokeWidth="1.5"><path d={`M${x} 125h52 M${x+45} 120l7 5-7 5`}/></g>)}
<text x="42" y="218" fontSize="12">Editable components / Original placement</text></svg></div>}
