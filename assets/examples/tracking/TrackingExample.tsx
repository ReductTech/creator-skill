import {useRef, useState} from 'react';
import {savePresentationData, submitPresentationData} from '@shuku/course-runtime/react';

// 新交互复制后换成自己的固定 UUID。改标题、换页或重排时保留。
const preferenceId = '5f892e51-16f6-47cb-afe4-cce95d6f6942';

export function TrackingExample() {
  const [choice, setChoice] = useState('');
  const [phase, setPhase] = useState<'editing'|'busy'|'retry'|'done'>('editing');
  const [feedback, setFeedback] = useState('');
  const busy = useRef(false);

  async function send() {
    if (!choice || busy.current || phase === 'done') return;
    busy.current = true;
    let saved = phase === 'retry';
    setPhase('busy');
    setFeedback('正在提交…');
    try {
      if (!saved) {
        await savePresentationData(preferenceId, {choice});
        saved = true;
      }
      const receipt = await submitPresentationData();
      setFeedback('提交成功，回执 ' + receipt.submission_id + '，时间 ' + receipt.submitted_at);
      setPhase('done');
    } catch (error) {
      setPhase(saved ? 'retry' : 'editing');
      const message = error instanceof Error ? error.message : '请检查网络与参与权限';
      setFeedback((saved ? '未收到回执，请重试原提交。' : '暂存失败，未提交。') + message);
    } finally {
      busy.current = false;
    }
  }

  return <section>
    <p>你更喜欢哪种讲解方式？点击提交会将本次选择发送给演示管理者。</p>
    <fieldset disabled={phase !== 'editing'}>
      <legend>选择一种方式</legend>
      {['图解','动画'].map((label, i) => {
        const value = i === 0 ? 'diagram' : 'animation';
        return <label key={value}>
          <input type="radio" name="preference" checked={choice === value}
            onChange={() => setChoice(value)} />{label}
        </label>;
      })}
    </fieldset>
    <button type="button" onClick={send} disabled={!choice || phase === 'busy' || phase === 'done'}>
      {phase === 'retry' ? '重试原提交' : '提交选择'}
    </button>
    <p role="status">{feedback}</p>
  </section>;
}
