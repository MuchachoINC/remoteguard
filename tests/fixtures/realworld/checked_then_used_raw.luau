-- expect: RG001@8:high RG005@6:medium
-- The checked copy is fine, but the raw value is what gets passed on.
local Teams = require(script.Parent.Teams)
local remote = game.ReplicatedStorage.Remotes.JoinTeam

remote.OnServerEvent:Connect(function(player: Player, team: any)
	local name = if typeof(team) == "string" then team else "neutral"
	player.Team = Teams.find(name) or team
	print(name)
end)
