import { NotificationCenter } from "../components/NotificationCenter";
export default function Inbox() {
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">Stay up to date</span>
          <h1>Inbox</h1>
          <p>
            Assignments, blocker updates and other notifications intended for
            you.
          </p>
        </div>
      </div>
      <section className="card">
        <NotificationCenter />
      </section>
    </>
  );
}
